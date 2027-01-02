"""A condition in a SELECT with no FROM is measured like any other: true on some inputs and false on others."""
import pytest

pytest.importorskip("sqlglot")
pytest.importorskip("duckdb")

from fixwitness import sqlequiv

SCHEMA = {"d": {"id": "text", "kind": "text"}}
OLD = "select case when (select count(*) from d where id = '43' and kind = 'x') = 0 then 'FAIL' else 'PASS' end as s"
NEW = "select case when (select count(*) from d where kind = 'x' and id = '43') = 0 then 'FAIL' else 'PASS' end as s"


def check(old, new):
    return sqlequiv.check_equivalence(old, new, SCHEMA, "duckdb", "duckdb", 200, 1337, False, literal_gate=True)


def test_reordered_terms_inside_the_test_are_the_same():
    record = check(OLD, NEW)
    assert record["verdict"] == "equivalent", record.get("detail")


def test_a_changed_value_is_still_found():
    assert check(OLD, NEW.replace("'43'", "'44'"))["verdict"] == "different"
