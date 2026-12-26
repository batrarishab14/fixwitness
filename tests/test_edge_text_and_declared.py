"""Pairs that differ only on accented text, tabs/newlines, or with a narrow declared type beside the change."""
import pytest

from fixwitness import pglocal, pgverify

pytest.importorskip("psycopg")
pytest.importorskip("sqlglot")

SCHEMA = "create table t(id int, name text, s smallint, amt numeric(4,2), code varchar(2));"


def _pg():
    try:
        pglocal.find_bin()
    except pglocal.Unavailable:
        pytest.skip("no PostgreSQL install")


@pytest.mark.parametrize("old, new", [
    ("select id, length(name) n from t", "select id, octet_length(name) n from t"),
    ("select id, trim(name) n from t", "select id, btrim(name, E' \\t\\n\\r') n from t"),
    ("select id, upper(name) n from t", 'select id, upper(name collate "C") n from t'),
])
def test_text_and_declared_types_are_not_same(old, new):
    _pg()
    rec = pgverify.verify_postgres(old, new, SCHEMA)
    assert rec["status"] != "PASS", rec.get("detail")


def test_values_fit_the_declared_types():
    _pg()
    rec = pgverify.verify_postgres("select id, name, s from t", "select name, id, s from t", SCHEMA)
    assert not rec.get("inputs_both_failed"), rec.get("inputs_both_failed")
