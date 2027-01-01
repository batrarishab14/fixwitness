"""Regression tests."""
import pytest

from fixwitness.standalone import verify_sql

SCHEMA = """create table a(id int, k int, amt int, st varchar, d date, f boolean);
create table b(id int, k int, qty int, nm varchar, d date, f boolean);"""

WRONG = {
    "having_ge_gt": ("select k from a group by k having count(*)>=20", "select k from a group by k having count(*)>20"),
    "having_distinct": ("select k from a group by k having count(distinct id)>=15", "select k from a group by k having count(distinct id)>15"),
    "left_len": ("select left(st,30) x from a", "select left(st,40) x from a"),
    "substr": ("select substr(st,8) x from a", "select substr(st,9) x from a"),
    "limit": ("select id from a order by id nulls first limit 50", "select id from a order by id nulls first limit 40"),
    "ntile": ("select id, ntile(10) over (order by id nulls first) n from a", "select id, ntile(12) over (order by id nulls first) n from a"),
    "like_split": ("select id from a where st like '%foo%bar%'", "select id from a where st like '%foo%' and st like '%bar%'"),
    "filter_term": ("select d,sum(amt) filter(where st='m' and k=7 and f) n from a group by d",
                    "select d,sum(amt) filter(where st='m' and k=7) n from a group by d"),
    "join_on_term": ("select a.id,b.qty from a left join b on a.k=b.k and b.nm='us' and b.f and a.st='m'",
                     "select a.id,b.qty from a left join b on a.k=b.k and b.nm='us' and a.st='m'"),
}


@pytest.mark.parametrize("name", sorted(WRONG))
def test_result_changing_edit_is_never_pass(name):
    old, new = WRONG[name]
    r = verify_sql(old, new, SCHEMA, dialect="duckdb")
    assert r["verdict"] not in ("equivalent", "PASS"), (name, r.get("verdict"), r.get("detail"))


@pytest.mark.needs("duckdb", "sqlglot")
def test_real_equivalent_rewrite_keeps_pass():
    r = verify_sql("select id from a where k > 1", "select id from a where k >= 2", SCHEMA, dialect="duckdb")
    assert r["verdict"] in ("equivalent", "PASS"), r.get("detail")
    r = verify_sql("select id, amt+1 x from a", "select id, 1+amt x from a", SCHEMA, dialect="duckdb")
    assert r["verdict"] in ("equivalent", "PASS"), r.get("detail")


def test_split_part_index_change_is_never_pass():
    r = verify_sql("select split_part(st,'-',4) x from a", "select split_part(st,'-',5) x from a", SCHEMA, dialect="duckdb")
    assert r["verdict"] not in ("equivalent", "PASS"), r.get("detail")


FX_SCHEMA = """create table orders (id integer, customer_id integer, amount double, discount double, status text, created_at timestamp);
create table customers (id integer, name text, region text, signup_date date);"""

KEEP_PASS = {
    "in_to_exists": ("select id from orders where customer_id in (select id from customers where region = 'EU')",
                     "select o.id from orders o where exists (select 1 from customers c where c.id = o.customer_id and c.region = 'EU')"),
    "date_range_to_trunc": ("select id from orders where created_at >= date '2024-01-01' and created_at < date '2024-02-01'",
                            "select id from orders where date_trunc('month', created_at) = date '2024-01-01'"),
    "count_star_to_count_1": ("select customer_id, count(*) n from orders group by customer_id",
                              "select customer_id, count(1) n from orders group by customer_id"),
}


@pytest.mark.needs("duckdb", "sqlglot")
@pytest.mark.parametrize("name", sorted(KEEP_PASS))
def test_correct_rewrite_keeps_pass(name):
    old, new = KEEP_PASS[name]
    r = verify_sql(old, new, FX_SCHEMA, dialect="duckdb")
    assert r["verdict"] in ("equivalent", "PASS"), (name, r.get("verdict"), r.get("detail"))


@pytest.mark.needs("duckdb", "sqlglot")
def test_cross_dialect_division_port_is_not_a_precision_change():
    from fixwitness import sqlequiv
    r = sqlequiv.check_equivalence("select id / 2 as h from orders", "select div(id, 2) as h from orders",
                                   {"orders": {"id": "integer"}}, "postgres", "bigquery", 200, 1337, False, literal_gate=True)
    assert r["verdict"] == "equivalent", r.get("detail")


@pytest.mark.needs("duckdb", "sqlglot")
def test_column_inside_a_comparison_is_not_a_bare_condition():
    # A left join to a de-duplicated table that cannot fan out. The new p.code is a column of a comparison,
    # not a condition of its own; negating it tests nothing, so it must not make the PASS UNSURE.
    from fixwitness import sqlequiv
    schema = {"orders": {"id": "integer", "promo": "text", "amount": "number"}, "promos": {"code": "text", "pct": "number"}}
    r = sqlequiv.check_equivalence("select sum(o.amount) as s from orders o",
                                   "select sum(o.amount) as s from orders o left join (select distinct code from promos) p on o.promo = p.code",
                                   schema, None, None, 200, 1337, False, literal_gate=True)
    assert r["verdict"] == "equivalent", r.get("detail")


@pytest.mark.needs("duckdb", "sqlglot")
def test_change_in_a_column_the_result_never_uses_keeps_pass():
    # dbt-utils: `select *` -> `select 1` under count(*); the literal can never change the output.
    from fixwitness import sqlequiv
    old = "select count(*) as n from (select * from t where not(a > 0)) q"
    new = "select count(*) as n from (select 1 from t where not(a > 0)) q"
    r = sqlequiv.check_equivalence(old, new, {"t": {"a": "integer"}}, None, None, 200, 1337, False, literal_gate=True)
    assert r["verdict"] == "equivalent", r.get("detail")


@pytest.mark.needs("sqlglot")
def test_outermost_order_by_change_is_left_to_the_order_check():
    # `order by 1` -> `order by 2`: only the order changes, which the order check reports; the gate must not turn it UNSURE.
    from fixwitness import sensitivity
    import sqlglot
    tree = sqlglot.parse_one("select a, b from t order by 1")
    assert all(sensitivity._inert(l) for l in tree.find_all(sqlglot.exp.Literal))
    tree = sqlglot.parse_one("select a, b from t order by 1 limit 3")   # with LIMIT the order decides which rows
    assert not any(sensitivity._inert(l) for l in tree.find_all(sqlglot.exp.Literal))


@pytest.mark.needs("sqlglot")
def test_boundary_operator_swap_with_no_input_on_the_boundary_is_never_pass():
    # The queries differ only where price * 0.0825 is exactly 100.
    from fixwitness import sqlequiv
    r = sqlequiv.check_equivalence("select id from l where price * 0.0825 >= 100", "select id from l where price * 0.0825 > 100",
                                   {"l": {"id": "integer", "price": "number"}}, None, None, 200, 1337, False, literal_gate=True)
    assert r["verdict"] != "equivalent", r.get("detail")


def test_sql_equiv_cli_runs_the_gates(tmp_path, capsys):
    from fixwitness.cli import main
    (tmp_path / "s.sql").write_text("create table t(id int, amt int);")
    (tmp_path / "old.sql").write_text("select id, amt from t")
    (tmp_path / "limit.sql").write_text("select id, amt from t limit 100")
    (tmp_path / "extra.sql").write_text("create temp table x as select 1;\nselect id, amt from t")
    for new in ("limit.sql", "extra.sql"):
        code = main(["sql-equiv", str(tmp_path / "old.sql"), str(tmp_path / new), "--schema", str(tmp_path / "s.sql")])
        out = capsys.readouterr().out
        assert code != 0 and "EQUIVALENT" not in out.split("\n")[0], (new, out[:300])


@pytest.mark.needs("duckdb", "sqlglot")
def test_same_leading_statements_still_compare_the_last():
    from fixwitness import sqlequiv
    r = sqlequiv.check_equivalence("create temp table x as select 1 as c;\nselect id from a where k > 1",
                                   "create temp table x as select 1 as c;\nselect id from a where k >= 2",
                                   {"a": {"id": "integer", "k": "integer"}}, None, None, 200, 1337, False)
    assert r["verdict"] == "equivalent", r.get("detail")
