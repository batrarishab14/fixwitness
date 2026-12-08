import datetime
import pathlib

import duckdb

HERE = pathlib.Path(__file__).resolve().parent
SCHEMA = (HERE / "schema.sql").read_text()

ORDERS = [
    (1, 1, "completed", 10.0, datetime.date(2024, 1, 1)),
    (2, 1, "completed", 5.5, datetime.date(2024, 1, 31)),
    (3, 2, "cancelled", 99.0, datetime.date(2024, 1, 15)),
    (4, 2, "pending", 20.0, datetime.date(2024, 2, 29)),
    (5, 3, "completed", 1.0, datetime.date(2023, 12, 31)),
    (6, 3, "completed", 2.0, None),
    (7, 4, "completed", 4.0, datetime.date(2024, 12, 15)),
]


def run(sql_name):
    con = duckdb.connect()
    con.execute(SCHEMA)
    con.executemany("insert into orders values (?, ?, ?, ?, ?)", ORDERS)
    return con.execute((HERE / sql_name).read_text()).fetchall()


def test_single_statement():
    con = duckdb.connect()
    assert len(con.extract_statements((HERE / "new.sql").read_text())) == 1


def test_matches_old():
    assert run("new.sql") == run("old.sql")


def test_expected_buckets():
    rows = run("new.sql")
    assert rows == [
        (datetime.date(2023, 12, 1), 1, 1.0),
        (datetime.date(2024, 1, 1), 2, 15.5),
        (datetime.date(2024, 2, 1), 1, 20.0),
        (datetime.date(2024, 12, 1), 1, 4.0),
        (None, 1, 2.0),  # NULL order_date forms its own group, as in old.sql
    ]


def test_month_column_is_date():
    rows = run("new.sql")
    dated = [r[0] for r in rows if r[0] is not None]
    assert all(isinstance(d, datetime.date) for d in dated)
    assert all(d.day == 1 for d in dated)
