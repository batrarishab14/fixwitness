import os

import duckdb

HERE = os.path.dirname(__file__)


def _run(fixture_sql):
    con = duckdb.connect()
    with open(os.path.join(HERE, "schema.sql")) as f:
        con.execute(f.read())
    if fixture_sql.strip():
        con.execute(fixture_sql)
    with open(os.path.join(HERE, "new.sql")) as f:
        rows = con.execute(f.read()).fetchall()
    con.close()
    return sorted(rows)


def test_rank_restarts_per_group_and_keeps_ties():
    rows = _run(
        "insert into t values ('x', 10), ('x', 10), ('x', 5), ('y', 7)"
    )
    assert rows == [("x", 5, 3), ("x", 10, 1), ("x", 10, 1), ("y", 7, 1)]


def test_empty_table_returns_no_rows():
    assert _run("") == []
