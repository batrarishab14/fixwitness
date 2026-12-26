"""--postgres-setup and --search-path: the repository's own functions, and bare against schema-qualified tables."""
import pytest

pytest.importorskip("sqlglot")
from fixwitness import pglocal, pgsetup, pgverify  # noqa: E402

SCHEMA = "create table orders (id integer, amount integer);"
FUNCTIONS = """
-- helper definitions, as a repository keeps them
\\echo loading
DROP FUNCTION IF EXISTS util.doubled(integer);
CREATE TABLE never_made (x int);
CREATE OR REPLACE FUNCTION util.tripled(v integer) RETURNS integer LANGUAGE sql AS $$ SELECT util.doubled(v) + v $$;
CREATE OR REPLACE FUNCTION util.doubled(v integer) RETURNS integer AS $body$
BEGIN RETURN v * 2; END; $body$ LANGUAGE plpgsql;
CREATE FUNCTION stamp() RETURNS timestamp LANGUAGE sql AS 'SELECT now()';
"""


def _need_postgres():
    pytest.importorskip("duckdb")
    pytest.importorskip("psycopg")
    try:
        pglocal.find_bin()
    except pglocal.Unavailable:
        pytest.skip("no local Postgres")


def test_only_definitions_are_read(tmp_path):
    (tmp_path / "f.sql").write_text(FUNCTIONS)
    found = pgsetup.read_setup([str(tmp_path)])
    assert [s.split("(")[0].split()[-1] for s in found] == ["util.tripled", "util.doubled", "stamp"]
    assert "v * 2; END;" in found[1]


def test_a_missing_path_is_no_verdict():
    rec = pgverify.verify_postgres("select id from orders", "select amount from orders", SCHEMA, setup=["/no/such"])
    assert rec["status"] == "UNSURE" and "does not exist" in rec["detail"]


@pytest.mark.parametrize("new,expected", [("select id, util.tripled(amount) as a from orders", "PASS"),
                                          ("select id, util.doubled(amount) as a from orders", "FAIL_DIVERGENCE")])
def test_the_repository_functions_are_there(tmp_path, new, expected):
    _need_postgres()
    (tmp_path / "f.sql").write_text(FUNCTIONS)
    old = "select id, amount * 3 as a from orders"
    rec = pgverify.verify_postgres(old, new, SCHEMA, max_inputs=60, setup=[str(tmp_path / "f.sql")])
    assert rec["status"] == expected, rec["detail"]
    assert any("2 of your definitions" in n and "stamp" in n for n in rec["notes"])


def test_bare_and_qualified_name_need_the_search_path_for_a_pass():
    _need_postgres()
    old, new = "select id from orders where amount > 4", "select id from shop.orders where 4 < amount"
    unproven = pgverify.verify_postgres(old, new, SCHEMA, max_inputs=60)
    assert unproven["status"] == "UNSURE" and "--search-path shop" in unproven["detail"]
    assert pgverify.verify_postgres(old, new, SCHEMA, max_inputs=60, search_path=["shop"])["status"] == "PASS"
    changed = pgverify.verify_postgres(old, new.replace("4 <", "5 <"), SCHEMA, max_inputs=60)
    assert changed["status"] == "FAIL_DIVERGENCE" and "assuming orders is shop.orders" in changed["detail"]


@pytest.mark.parametrize("old,new", [
    ("select id from a.orders", "select id from b.orders"),
    ("select o.id from orders o join shop.orders p on o.id = p.id", "select id from orders"),
])
def test_names_that_may_be_two_tables_are_refused(old, new):
    rec = pgverify.verify_postgres(old, new, SCHEMA, search_path=["shop"])
    assert rec["status"] == "UNSURE" and "two different schema names" in rec["detail"]
