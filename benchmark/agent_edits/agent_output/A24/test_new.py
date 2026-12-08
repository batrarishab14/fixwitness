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


def test_counts_distinct_customers_with_null_as_one_value():
    rows = _run(
        "insert into orders values (1, 'c1'), (2, 'c1'), (3, 'c2'), (4, NULL), (5, NULL)"
    )
    # Old form counted distinct values including NULL once: c1, c2, NULL -> 3.
    assert rows == [(3,)]


def test_no_null_customers():
    rows = _run("insert into orders values (1, 'c1'), (2, 'c2'), (3, 'c2')")
    assert rows == [(2,)]


def test_empty_table_returns_zero():
    assert _run("") == [(0,)]
