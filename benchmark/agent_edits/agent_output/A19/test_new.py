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


def test_keeps_lookup_values_and_nulls_including_duplicates():
    rows = _run("insert into t values ('a'), ('b'), ('d'), (NULL), ('c'), ('a')")
    assert rows == sorted(
        [("a",), ("a",), ("b",), ("c",), (None,)], key=_key
    )


def test_no_lookup_match_and_no_null_gives_nothing():
    assert _run("insert into t values ('x'), ('y')") == []


def test_empty_table_returns_nothing():
    assert _run("") == []
