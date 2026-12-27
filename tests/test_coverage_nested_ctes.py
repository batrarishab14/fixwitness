"""Coverage probes see the same CTEs as the SELECT they test, wherever the WITH is written."""
from types import SimpleNamespace

import pytest

sqlglot = pytest.importorskip("sqlglot")
duckdb = pytest.importorskip("duckdb")

from fixwitness import coverage, sqlequiv

SCHEMA = {"t": {"x": "text", "y": "text", "z": "text", "w": "text", "n": "integer"}}
OLD = "upper(x || y) = reverse(z || y) and length(x) > 1"
NEW = "upper(x || y) = reverse(z || w) and length(x) > 1"
BODY = "select n, case when {} then 1 else 0 end as f from s"
WRAPPERS = [
    "with s as (select * from t) {}",
    "select * from (with s as (select * from t) {}) as q",
    "with a as (select * from t) select * from (with s as (select * from a) {}) as q",
]


@pytest.mark.parametrize("wrapper", WRAPPERS)
def test_untested_change_is_reported_in_nested_queries(wrapper):
    old, new = (wrapper.format(BODY.format(c)) for c in (OLD, NEW))
    record = sqlequiv.check_equivalence(old, new, SCHEMA, "duckdb", "duckdb", literal_gate=True)
    assert record["verdict"] == "unverified"
    assert record["coverage"]["gaps"]
    assert not record["coverage"]["not_analysed"]


def _count(sql: str, statement: str) -> int:
    """Rows the SELECT written as `statement` returns when run with the CTEs it can see."""
    tree = sqlglot.parse_one(sql, read="duckdb")
    select = next(s for s in tree.find_all(sqlglot.exp.Select) if s.sql("duckdb").startswith(statement))
    probe = sqlglot.exp.select("count(*)").from_("s")
    with duckdb.connect() as con:
        return con.execute(coverage._with_ctes(tree, select, probe).sql("duckdb")).fetchone()[0]


def test_a_name_defined_twice_resolves_as_in_the_query():
    sql = ("with s as (select * from range(5) r(n)) "
           "select * from (with s as (select * from s where n > 2) select n from s) q")
    assert _count(sql, "WITH s AS (SELECT * FROM s") == 2


def test_recursive_term_is_not_probed():
    sql = ("with recursive s as (select 1 as n union all select n + 1 from s where n < 3) select * from s")
    tree = sqlglot.parse_one(sql, read="duckdb")
    term = next(s for s in tree.find_all(sqlglot.exp.Select) if s.args.get("where") is not None)
    with pytest.raises(ValueError):
        coverage._with_ctes(tree, term, sqlglot.exp.select("1"))


def test_qualify_probe_applies_a_shadowing_cte_once():
    # applied twice, the inner `t` would add 1 twice and the filter below would keep nothing
    sql = ("select * from (with t as (select n + 1 as n from t where n < 2) select n from t "
           "qualify row_number() over (order by n) = 1) q")
    new = sql.replace(") = 1", ") <= 1")
    rows = [SimpleNamespace(tables={"t": [{"n": 1}, {"n": 0}]})]
    report = coverage.coverage_gaps(sql, new, {"t": {"n": "integer"}}, "duckdb", "duckdb", rows)
    assert not report["not_analysed"]
    assert report["changed"]
