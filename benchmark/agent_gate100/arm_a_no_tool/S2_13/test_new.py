import pathlib
from datetime import date, timedelta

import duckdb

HERE = pathlib.Path(__file__).parent


def run(sql_name):
    con = duckdb.connect()
    con.execute((HERE / "schema.sql").read_text())
    return [r[0] for r in con.execute((HERE / sql_name).read_text()).fetchall()]


def test_january_2024_inclusive_of_31st():
    days = run("new.sql")
    expected = [date(2024, 1, 1) + timedelta(days=i) for i in range(31)]
    assert sorted(days) == expected


def test_no_duplicates_and_31_rows():
    days = run("new.sql")
    assert len(days) == 31
    assert len(set(days)) == 31


def test_matches_old_query():
    assert sorted(run("new.sql")) == sorted(run("old.sql"))
