import pathlib

import duckdb

HERE = pathlib.Path(__file__).parent

DATA = """
insert into buildings values ('North', 10), ('South', 5), ('East', 8), ('West', 3);
insert into employees values
 (1, 'Ann', 'North'),
 (2, 'Bob', 'North'),
 (3, 'Cy',  'South');
"""


def connect(data_sql):
    con = duckdb.connect()
    con.execute((HERE / "schema.sql").read_text())
    con.execute(data_sql)
    return con


def run(con, name):
    return con.execute((HERE / name).read_text()).fetchall()


def test_buildings_without_employees():
    con = connect(DATA)
    assert sorted(run(con, "new.sql")) == [("East",), ("West",)]


def test_matches_original_query():
    con = connect(DATA)
    assert sorted(run(con, "new.sql")) == sorted(run(con, "old.sql"))


def test_no_buildings():
    con = connect("")
    assert run(con, "new.sql") == []
