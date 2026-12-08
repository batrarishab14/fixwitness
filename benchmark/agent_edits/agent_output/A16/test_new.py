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


def test_filter_matches_original_predicate():
    fixture = """
        insert into t values
            (6, 2), (6, 5), (3, 1), (5, 2), (7, 3), (2, 9);
    """
    # NOT (a > 5 AND b < 3) keeps every row except (6, 2).
    expected = [(6, 5), (3, 1), (5, 2), (7, 3), (2, 9)]
    assert _run(fixture) == sorted(expected, key=repr)


def test_null_rows_follow_three_valued_logic():
    fixture = """
        insert into t values (NULL, 1), (NULL, 5), (6, NULL), (3, NULL);
    """
    # (NULL, 1): NOT(NULL AND TRUE) is NULL, dropped.
    # (NULL, 5): NOT(NULL AND FALSE) is TRUE, kept.
    # (6, NULL): NOT(TRUE AND NULL) is NULL, dropped.
    # (3, NULL): NOT(FALSE AND NULL) is TRUE, kept.
    expected = [(None, 5), (3, None)]
    assert _run(fixture) == sorted(expected, key=repr)
