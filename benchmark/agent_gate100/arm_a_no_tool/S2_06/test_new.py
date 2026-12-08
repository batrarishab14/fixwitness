import pathlib

import duckdb

HERE = pathlib.Path(__file__).parent

ROWS = [
    (1, 1, "completed", 10.0, "2024-01-01"),
    (2, 1, "completed", None, "2024-01-02"),
    (3, 1, "returned", 3.0, "2024-01-03"),
    (4, 1, "placed", 2.0, "2024-01-04"),
    (5, 2, "placed", 4.0, "2024-01-05"),
    (6, 3, "cancelled", 9.0, "2024-01-06"),
]


def run(sql_name, rows=ROWS):
    con = duckdb.connect()
    con.execute((HERE / "schema.sql").read_text())
    for r in rows:
        con.execute("insert into orders values (?, ?, ?, ?, ?)", list(r))
    return con.execute((HERE / sql_name).read_text()).fetchall()


def as_dict(rows):
    return {r[0]: tuple(r[1:]) for r in rows}


def test_sums_by_status_per_customer():
    assert as_dict(run("new.sql")) == {
        1: (10.0, 3.0, 2.0),
        2: (0, 0, 4.0),
        3: (0, 0, 0),
    }


def test_missing_status_gives_zero_not_null():
    rows = run("new.sql", [(1, 7, "placed", 1.0, "2024-01-01")])
    assert rows == [(7, 0, 0, 1.0)]


def test_matches_old_query():
    assert sorted(run("new.sql")) == sorted(run("old.sql"))
