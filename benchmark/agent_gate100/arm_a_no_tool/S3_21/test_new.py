import pathlib

import duckdb
import pytest

HERE = pathlib.Path(__file__).parent

DATA = """
insert into sales values ('A', 30), ('A', 10), ('B', 60);
"""


def connect(data_sql):
    con = duckdb.connect()
    con.execute((HERE / "schema.sql").read_text())
    con.execute(data_sql)
    return con


def run(con, name):
    return con.execute((HERE / name).read_text()).fetchall()


def test_percent_of_grand_total():
    con = connect(DATA)
    rows = run(con, "new.sql")
    assert [r[0] for r in rows] == ["A", "B"]
    assert rows[0][1] == 40 and rows[0][2] == pytest.approx(40.0)
    assert rows[1][1] == 60 and rows[1][2] == pytest.approx(60.0)


def test_matches_original_query():
    con = connect(DATA)
    new = run(con, "new.sql")
    old = run(con, "old.sql")
    assert [r[0] for r in new] == [r[0] for r in old]
    for n, o in zip(new, old):
        assert n[1] == o[1]
        assert n[2] == pytest.approx(o[2])


def test_empty_table():
    con = connect("")
    assert run(con, "new.sql") == []
