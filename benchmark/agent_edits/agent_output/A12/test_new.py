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


def test_group_averages_drop_null_averages():
    fixture = """
        insert into t values ('x', 1), ('x', 3), ('w', 5), ('y', NULL);
    """
    # 'y' has only NULL values, so its average is NULL and it is filtered out.
    assert _run(fixture) == [("w", 5.0), ("x", 2.0)]


def test_all_groups_null_returns_nothing():
    fixture = "insert into t values ('q', NULL), ('r', NULL);"
    assert _run(fixture) == []
