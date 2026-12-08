import os

import duckdb

HERE = os.path.dirname(__file__)


def _key(row):
    return tuple((v is None, "" if v is None else v) for v in row)


def _run(a_sql, b_sql=""):
    con = duckdb.connect()
    with open(os.path.join(HERE, "schema.sql")) as f:
        con.execute(f.read())
    if a_sql.strip():
        con.execute(a_sql)
    if b_sql.strip():
        con.execute(b_sql)
    with open(os.path.join(HERE, "new.sql")) as f:
        rows = con.execute(f.read()).fetchall()
    con.close()
    return sorted(rows, key=_key)


def test_removes_matching_pairs_keeps_duplicates_and_null_keys():
    rows = _run(
        "insert into a values (1, 'p'), (1, 'p'), (2, 'q'), (NULL, 'r')",
        "insert into b values (1, 'p'), (NULL, 'r')",
    )
    # (1,'p') matches b and is removed, both copies. (NULL,'r') never matches, so it stays.
    assert rows == sorted([(2, "q"), (None, "r")], key=_key)


def test_empty_b_returns_all_of_a():
    rows = _run("insert into a values (1, 'p'), (1, 'p')")
    assert rows == [(1, "p"), (1, "p")]


def test_empty_a_returns_nothing():
    assert _run("", "insert into b values (1, 'p')") == []
