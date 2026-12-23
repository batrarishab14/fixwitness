"""The SQL adapter reuses one DuckDB per thread for plain SELECTs: no table may leak from one run into the next."""
import pytest

pytest.importorskip("duckdb")
pytest.importorskip("sqlglot")

from fixwitness.equiv import sql_adapter  # noqa: E402


def test_tables_do_not_leak_between_runs():
    a = {"t": {"x": "integer"}}
    b = {"u": {"y": "integer"}}
    r1 = sql_adapter.execute("SELECT x FROM t", None, a, {"t": [(1,), (2,)]})
    assert sorted(r1.rows) == [(1,), (2,)]
    # same table name, other contents: the first run's rows must be gone
    r2 = sql_adapter.execute("SELECT x FROM t", None, a, {"t": [(5,)]})
    assert r2.rows == [(5,)]
    # a table from the first run must not be readable now
    with pytest.raises(Exception):
        sql_adapter.execute("SELECT x FROM t", None, b, {"u": [(1,)]})


def test_failed_query_does_not_poison_the_next_run():
    a = {"t": {"x": "integer"}}
    with pytest.raises(Exception):
        sql_adapter.execute("SELECT nope FROM t", None, a, {"t": [(1,)]})
    assert sql_adapter.execute("SELECT x FROM t", None, a, {"t": [(3,)]}).rows == [(3,)]


def test_non_select_gets_a_fresh_connection():
    assert not sql_adapter._plain_select("CREATE TABLE z AS SELECT 1")
    assert not sql_adapter._plain_select("SELECT 1; DROP TABLE t")
    assert sql_adapter._plain_select("  WITH c AS (SELECT 1) SELECT * FROM c")
