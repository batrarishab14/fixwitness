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


def test_union_removes_duplicates_within_and_across_tables():
    fixture = """
        insert into a values (1), (2), (2), (NULL);
        insert into b values (2), (3), (NULL), (NULL);
    """
    expected = sorted([(1,), (2,), (3,), (None,)], key=repr)
    assert _run(fixture) == expected


def test_union_with_one_empty_side():
    fixture = "insert into b values (5), (5);"
    assert _run(fixture) == [(5,)]
