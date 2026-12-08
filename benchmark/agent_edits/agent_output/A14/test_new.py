import datetime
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


def test_running_total_over_distinct_dates():
    fixture = """
        insert into t values
            ('2024-01-01', 5),
            ('2024-01-02', 3),
            ('2024-01-03', -2);
    """
    expected = [
        (datetime.date(2024, 1, 1), 5, 5),
        (datetime.date(2024, 1, 2), 3, 8),
        (datetime.date(2024, 1, 3), -2, 6),
    ]
    assert _run(fixture) == sorted(expected, key=repr)


def test_running_total_with_single_row():
    fixture = "insert into t values ('2024-06-30', 42);"
    assert _run(fixture) == [(datetime.date(2024, 6, 30), 42, 42)]
