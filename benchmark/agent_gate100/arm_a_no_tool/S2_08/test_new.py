import pathlib
from datetime import date

import duckdb

HERE = pathlib.Path(__file__).parent

ROWS = [
    (1, 10, "placed", 5.0, "2024-01-01"),
    (2, 10, "placed", 6.0, "2024-03-01"),
    (3, 11, "placed", 7.0, None),
    (4, 11, "placed", 8.0, "2024-02-01"),
    (5, 12, "placed", 9.0, "2024-02-10"),
]


def run(sql_name, rows=ROWS):
    con = duckdb.connect()
    con.execute((HERE / "schema.sql").read_text())
    for r in rows:
        con.execute("insert into orders values (?, ?, ?, ?, ?)", list(r))
    return con.execute((HERE / sql_name).read_text()).fetchall()


def test_latest_order_per_customer():
    rows = sorted(run("new.sql"), key=lambda r: r[1])
    assert rows == [
        (2, 10, 6.0),
        (4, 11, 8.0),
        (5, 12, 9.0),
    ]


def test_null_date_is_not_preferred():
    rows = {r[1]: r for r in run("new.sql")}
    assert rows[11][0] == 4


def test_single_order_customer_returned():
    rows = run("new.sql", [(9, 20, "placed", 1.5, "2024-05-05")])
    assert rows == [(9, 20, 1.5)]


def test_matches_old_query():
    assert sorted(run("new.sql"), key=lambda r: r[1]) == sorted(
        run("old.sql"), key=lambda r: r[1]
    )
