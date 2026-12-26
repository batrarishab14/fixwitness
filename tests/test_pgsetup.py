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


def test_grants_comments_and_owner_beside_a_view_are_left_out():
    text = ("create or replace view v.x as select id from orders;\nalter view v.x owner to dbadmin;\n"
            "comment on view v.x is 'ids; all';\ngrant select on v.x to bot;\nrevoke all on v.x from public;\nanalyze v.x;")
    assert pgverify.split_file(text)[0] == "select id from orders"


@pytest.mark.parametrize("text", ["select 1 from orders; alter table orders drop column amount",
                                  "select 1 from orders; delete from orders", "grant select on orders to bot"])
def test_other_statements_still_refuse_the_file(text):
    with pytest.raises(pgverify.Refused):
        pgverify.split_file(text)


def test_placeholders_take_only_the_given_values():
    used = set()
    text = pgverify.fill("select '{{ ds }}', {{ params.col }}, {{ macros.f(ds) }}", {"ds": "2026-01-31"}, used)
    assert text == "select '2026-01-31', {{ params.col }}, {{ macros.f(ds) }}" and used == {"ds"}


def test_table_definitions_come_from_the_folder(tmp_path):
    (tmp_path / "a.sql").write_text("CREATE TABLE shop.orders (id integer PRIMARY KEY, amount integer NOT NULL);")
    (tmp_path / "b.sql").write_text("create table two (x int);\ncreate table two (x text);")
    ddl = pgsetup.tables_for(str(tmp_path), [("shop", "orders"), ("", "two"), ("", "gone")], [])
    assert ddl.startswith('CREATE TABLE "orders" (id INT') and "two" not in ddl and "gone" not in ddl


def test_a_value_and_a_folder_give_a_verdict_that_says_so(tmp_path):
    _need_postgres()
    (tmp_path / "t.sql").write_text("create table orders (id integer, at timestamp(0) without time zone);")
    old = "create view v as select id from orders where at >= '{{ ds }}';\ngrant select on v to bot;"
    rec = pgverify.verify_postgres(old, old.replace(">=", ">"), max_inputs=60, tables_from=str(tmp_path),
                                   variables={"ds": "2024-06-15 12:30:00"})
    assert rec["status"] == "FAIL_DIVERGENCE" and "checked only with ds=" in rec["detail"], rec["detail"]
