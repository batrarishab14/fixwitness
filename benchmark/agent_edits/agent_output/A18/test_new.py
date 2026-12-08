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


def test_counts_paid_and_other_rows_in_one_pass():
    rows = _run(
        "insert into t values ('paid', 1), ('paid', 2), ('open', 3), (NULL, 4)"
    )
    # NULL status is neither 'paid' nor <> 'paid', so it is not counted in either.
    assert rows == [(2, 1)]


def test_empty_table_returns_zero_counts():
    assert _run("") == [(0, 0)]
