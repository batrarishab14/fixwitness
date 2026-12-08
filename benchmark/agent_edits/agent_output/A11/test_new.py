import os

import duckdb

HERE = os.path.dirname(os.path.abspath(__file__))


def _run(fixture_sql):
    con = duckdb.connect()
    con.execute(open(os.path.join(HERE, "schema.sql")).read())
    con.execute(fixture_sql)
    rows = con.execute(open(os.path.join(HERE, "new.sql")).read()).fetchall()
    con.close()
    return sorted(rows, key=repr)


def test_orders_with_a_return_are_returned():
    # Each order has at most one return row, so the join and EXISTS agree.
    fixture = """
        insert into orders values (1, 'ann'), (2, 'ben'), (3, 'cy');
        insert into returns values (1, 'damaged'), (3, 'late');
    """
    assert _run(fixture) == [(1,), (3,)]


def test_orders_without_returns_are_excluded():
    fixture = "insert into orders values (7, 'dee');"
    assert _run(fixture) == []
