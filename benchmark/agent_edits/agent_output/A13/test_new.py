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


def test_keeps_only_unmatched_rows():
    fixture = """
        insert into a values (1, 'p'), (2, 'q'), (3, NULL), (4, 'r');
        insert into b values (10, 'p'), (11, 'p'), (12, 'r');
    """
    # 1 and 4 have matches; 2 has none; 3 has a NULL key, which never matches.
    assert _run(fixture) == [(2,), (3,)]


def test_no_b_rows_keeps_all_a_rows():
    fixture = "insert into a values (5, 'z'), (6, 'z');"
    assert _run(fixture) == [(5,), (6,)]
