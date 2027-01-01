"""STRUCT and LIST columns keep their exact type and get struct/list values (see sqlequiv.nested_pool)."""
import pytest
from fixwitness.sqlequiv import check_equivalence, parse_schema
from fixwitness.equiv.sql_adapter import execute


def _schema():
    return parse_schema("create table orders (id integer, meta struct(region varchar, qty integer, d date), "
                        "tags integer[], amount double);", "duckdb")


@pytest.mark.needs("sqlglot")
def test_nested_kinds_are_kept_exact():
    s = _schema()["orders"]
    assert s["meta"].startswith("nested:STRUCT(") and s["tags"].startswith("nested:")


@pytest.mark.needs("duckdb", "sqlglot")
def test_struct_fields_and_empty_arrays_load_with_nulls():
    schema = {"orders": {"id": "integer", "meta": "nested:STRUCT(region TEXT, qty INT)", "tags": "nested:INT[]"}}
    rows = {"orders": [(1, {"region": "a", "qty": 2}, [1, None]), (2, None, None), (3, {"region": None, "qty": None}, [])]}
    out = execute("select id, meta.region r, len(tags) n from orders order by id", "duckdb", schema, rows).rows
    assert out == [(1, "a", 2), (2, None, None), (3, None, 0)]


@pytest.mark.needs("duckdb", "sqlglot")
def test_equivalent_rewrite_is_not_flagged():
    r = check_equivalence("select id, meta.qty q from orders", "select id, meta.qty q from orders", _schema(),
                          "duckdb", "duckdb", max_inputs=60, prove=False)
    assert r["verdict"] == "equivalent"


@pytest.mark.needs("duckdb", "sqlglot")
def test_coalesce_on_null_struct_field_is_caught():
    r = check_equivalence("select id, meta.qty q from orders", "select id, coalesce(meta.qty, 0) q from orders",
                          _schema(), "duckdb", "duckdb", max_inputs=80, prove=False)
    assert r["verdict"] == "different"
