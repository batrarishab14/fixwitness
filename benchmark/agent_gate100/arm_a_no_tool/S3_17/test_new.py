import pathlib

import duckdb

HERE = pathlib.Path(__file__).parent

DATA = """
insert into sales values
 (1, '2024-01-14 23:59:59', 10),
 (2, '2024-01-15 00:00:00', 20),
 (3, '2024-01-15 23:59:59.999999', 30),
 (4, '2024-01-16 00:00:00', 40),
 (5, NULL, 50);
"""


def connect(data_sql):
    con = duckdb.connect()
    con.execute((HERE / "schema.sql").read_text())
    con.execute(data_sql)
    return con


def run(con, name):
    return con.execute((HERE / name).read_text()).fetchall()


def test_only_sales_on_the_day():
    con = connect(DATA)
    assert sorted(run(con, "new.sql")) == [(2, 20.0), (3, 30.0)]


def test_matches_original_query():
    con = connect(DATA)
    assert sorted(run(con, "new.sql")) == sorted(run(con, "old.sql"))


def test_empty_table():
    con = connect("")
    assert run(con, "new.sql") == []
