import os

import duckdb

HERE = os.path.dirname(__file__)


def _key(row):
    return tuple((v is None, "" if v is None else v) for v in row)


def _run(fixture_sql):
    con = duckdb.connect()
    with open(os.path.join(HERE, "schema.sql")) as f:
        con.execute(f.read())
    if fixture_sql.strip():
        con.execute(fixture_sql)
    with open(os.path.join(HERE, "new.sql")) as f:
        rows = con.execute(f.read()).fetchall()
    con.close()
    return sorted(rows, key=_key)


def test_average_matches_sum_over_count_star_with_nulls():
    rows = _run(
        "insert into t values "
        "('a', 1), ('a', 2), "
        "('b', NULL), ('b', NULL), "
        "('c', 3), ('c', NULL)"
    )
    # a: 3/2; b: all NULL so NULL; c: 3/2 (the NULL row still counts in the divisor)
    assert rows == [("a", 1.5), ("b", None), ("c", 1.5)]


def test_empty_table_returns_no_groups():
    assert _run("") == []
