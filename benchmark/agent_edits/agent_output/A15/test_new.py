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


def test_full_name_joins_with_space():
    fixture = "insert into t values ('Ada', 'Lovelace'), ('Alan', 'Turing');"
    assert _run(fixture) == sorted([("Alan Turing",), ("Ada Lovelace",)], key=repr)


def test_null_part_gives_null_full_name():
    # || propagates NULL; the expected result keeps that behaviour.
    fixture = "insert into t values ('Alan', NULL);"
    assert _run(fixture) == [(None,)]
