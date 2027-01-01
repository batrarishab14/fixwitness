"""verify --postgres-local: what is refused, and (where Postgres is installed) what is decided."""
import pytest

pytest.importorskip("sqlglot")
from fixwitness import pglocal, pgverify  # noqa: E402

BASE = "DROP TABLE IF EXISTS d.x; CREATE TABLE d.x AS SELECT id, amount FROM s.orders WHERE amount > 40;"


@pytest.mark.parametrize("sql", [
    "UPDATE s.orders SET amount = 1; COMMIT",
    "SELECT 1; COMMIT",
    "SELECT * FROM s.orders; DROP TABLE s.orders",
    "COMMIT",
    "TRUNCATE s.orders",
    "DROP TABLE a, b; SELECT 1",
])
def test_only_one_query_per_file(sql):
    with pytest.raises(pgverify.Refused):
        pgverify.check_query(pgverify.split_file(sql)[0])


@pytest.mark.parametrize("sql", [
    "WITH z AS (DELETE FROM t RETURNING *) SELECT * FROM z",
    "SELECT * INTO u FROM t",
    "SELECT * FROM t FOR UPDATE",
    "SELECT now() FROM t",
    "SELECT random() FROM t",
    "SELECT pg_read_file('/etc/passwd') FROM t",
    "SELECT set_config('a', 'b', false) FROM t",
    "SELECT nextval('s') FROM t",
    "SELECT array_agg(a) FROM t",
    "SELECT * FROM pg_catalog.pg_authid",
    "SELECT 'now'::timestamp FROM t",
])
def test_refused_queries(sql):
    with pytest.raises(pgverify.Refused):
        pgverify.check_query(sql)


def test_the_query_is_run_as_written():
    query, wrapper = pgverify.split_file(BASE)
    assert query == "SELECT id, amount FROM s.orders WHERE amount > 40" and len(wrapper) == 2
    assert pgverify.check_query(query) == [("s", "orders")]


def _need_postgres():
    pytest.importorskip("duckdb")
    pytest.importorskip("psycopg")
    try:
        pglocal.find_bin()
    except pglocal.Unavailable:
        pytest.skip("no local Postgres")


@pytest.mark.parametrize("new,expected", [
    (BASE.replace("> 40", "> 4"), "FAIL_DIVERGENCE"),
    ("-- note\n" + BASE, "PASS"),
    (BASE.replace("amount > 40", "40 < amount"), "PASS"),
    (BASE.replace("amount > 40", "amount > 40 AND amount < 0"), "FAIL_DIVERGENCE"),
])
def test_on_a_real_postgres(new, expected):
    _need_postgres()
    assert pgverify.verify_postgres(BASE, new)["status"] == expected


def test_no_rows_is_no_verdict():
    """Two queries that both return nothing on every input agree, which proves nothing."""
    _need_postgres()
    empty = BASE.replace("amount > 40", "amount > 40 AND amount < 0")
    assert pgverify.verify_postgres(empty, empty.replace("id, amount", "amount AS id, id AS amount"))["status"] != "PASS"


@pytest.mark.parametrize("old,new", [
    ("SELECT id, $$A$$ AS k FROM t", "SELECT id, $$a$$ AS k FROM t"),
    ("SELECT id, E'A' AS k FROM t", "SELECT id, E'a' AS k FROM t"),
    ('SELECT id AS "A" FROM t', 'SELECT id AS "a" FROM t'),
    ("SELECT id, x FROM t ORDER BY x", "SELECT id, x FROM t ORDER BY x DESC"),
    ("SELECT id, x FROM t", "SELECT id, x - 1 AS x FROM t"),
])
def test_wrong_pass_cases_found_on_24_dec(old, new):
    _need_postgres()
    assert pgverify.verify_postgres(old, new)["status"] != "PASS"


def test_large_exact_numbers_are_not_compared_with_a_tolerance():
    from decimal import Decimal

    from fixwitness.equiv.types import cells_equal
    assert not cells_equal(2147483647, 2147483646)
    assert not cells_equal(Decimal("10000000000.01"), Decimal("10000000000.02"))
    assert cells_equal(1, Decimal("1.00"))


def test_a_switched_table_is_not_a_difference_by_itself():
    """Two differently named tables get different made-up rows; that alone must not be reported as a change."""
    _need_postgres()
    old = "SELECT id, amount FROM orders WHERE amount > 40"
    assert pgverify.verify_postgres(old, old.replace("orders", "stg_orders"))["status"] == "UNSURE"
    changed = pgverify.verify_postgres(old, old.replace("orders", "stg_orders").replace("> 40", "> 4"))
    assert changed["status"] == "FAIL_DIVERGENCE" and "assuming stg_orders" in changed["detail"]


@pytest.mark.parametrize("key,new,expected", [
    (" primary key", "SELECT visit_id, 1::bigint AS n FROM visits", "UNSURE"),
    ("", "SELECT visit_id, 1::bigint AS n FROM visits", "FAIL_DIVERGENCE"),
    (" primary key", "SELECT visit_id, 2::bigint AS n FROM visits", "FAIL_DIVERGENCE"),
])
def test_declared_key_limits_the_inputs(key, new, expected):
    _need_postgres()
    schema = f"create table visits (visit_id bigint{key}, fee numeric(10,2));"
    old = "SELECT visit_id, count(*) AS n FROM visits GROUP BY visit_id"
    rec = pgverify.verify_postgres(old, new, schema)
    assert rec["status"] == expected, rec["detail"]
