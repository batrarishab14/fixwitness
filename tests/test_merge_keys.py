"""A change of which rows count as duplicates is not `equivalent` just because no input showed it, and numbering rows
with nothing to order by is not a difference."""
import pytest

pytest.importorskip("sqlglot")
pytest.importorskip("duckdb")

from fixwitness.sqlequiv import check_equivalence  # noqa: E402

LINKS = {"links": {"cmte": "text", "cand_year": "text", "year": "text"}, "totals": {"cmte": "text", "cycle": "text", "v": "integer"}}
HEAD = "with y as ({}) select t.v, y.cand_year from totals t left join y using (cmte, cycle)"


def run(old, new, schema):
    return check_equivalence(old, new, schema, "duckdb", "duckdb", literal_gate=True)


def test_group_by_turned_into_distinct_on_fewer_keys_is_not_same():
    old = HEAD.format("select cmte, cand_year, year as cycle from links group by cmte, cand_year, cycle")
    new = HEAD.format("select distinct on (year, cmte) cmte, cand_year, year as cycle from links "
                      "order by cmte, year, cand_year")
    assert run(old, new, LINKS)["verdict"] != "equivalent"


def test_distinct_written_as_group_by_is_still_same():
    old = HEAD.format("select distinct cmte, cand_year, year as cycle from links")
    new = HEAD.format("select cmte, cand_year, year as cycle from links group by 1, 2, 3")
    assert run(old, new, LINKS)["verdict"] == "equivalent"


def test_row_number_over_nothing_is_not_evidence_of_a_difference():
    old = "select row_number() over () as idx, a.k, b.v from a join b on a.k = b.k"
    new = "select row_number() over () as idx, a.k, b.v from b join a on a.k = b.k"
    schema = {"a": {"k": "integer"}, "b": {"k": "integer", "v": "integer"}}
    assert run(old, new, schema)["verdict"] != "different"


def test_only_the_free_numbers_are_ignored():
    from fixwitness.equiv.adapter import Table
    from fixwitness.sqlequiv import _same_but_for_numbers
    sql = "select row_number() over () as idx, k from a"
    one, other = Table(["idx", "k"], [(1, "x"), (2, "y")]), Table(["idx", "k"], [(2, "x"), (1, "y")])
    changed = Table(["idx", "k"], [(1, "x"), (2, "z")])
    assert _same_but_for_numbers(("ok", one), ("ok", other), (sql, sql), ("duckdb", "duckdb"))
    assert not _same_but_for_numbers(("ok", one), ("ok", changed), (sql, sql), ("duckdb", "duckdb"))
    ordered = "select row_number() over (order by k) as idx, k from a"
    assert not _same_but_for_numbers(("ok", one), ("ok", other), (ordered, ordered), ("duckdb", "duckdb"))


def test_distinct_in_a_list_behind_in_does_not_matter():
    schema = {"a": {"k": "integer"}, "b": {"k": "integer"}}
    old = "select k from a where k in (select distinct k from b)"
    new = "select k from a where k in (select k from b)"
    assert run(old, new, schema)["verdict"] == "equivalent"
