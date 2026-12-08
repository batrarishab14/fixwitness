import os

import duckdb

HERE = os.path.dirname(__file__)


def _run(fixture_sql):
    con = duckdb.connect()
    with open(os.path.join(HERE, "schema.sql")) as f:
        con.execute(f.read())
    if fixture_sql.strip():
        con.execute(fixture_sql)
    with open(os.path.join(HERE, "new.sql")) as f:
        rows = con.execute(f.read()).fetchall()
    con.close()
    return sorted(rows)


def test_returns_all_rows_tied_at_maximum():
    rows = _run("insert into t values (1, 5), (2, 9), (3, 9), (4, NULL)")
    assert rows == [(2, 9), (3, 9)]


def test_all_null_values_return_no_rows():
    assert _run("insert into t values (1, NULL), (2, NULL)") == []


def test_empty_table_returns_no_rows():
    assert _run("") == []
