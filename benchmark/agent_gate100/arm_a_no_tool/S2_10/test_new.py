import pathlib

import duckdb
import pytest

HERE = pathlib.Path(__file__).parent


def run(sql_name, num, den):
    con = duckdb.connect()
    con.execute((HERE / "schema.sql").read_text())
    con.execute("insert into t values (1, ?, ?)", [num, den])
    return con.execute((HERE / sql_name).read_text()).fetchall()


@pytest.mark.parametrize(
    "num, den, expected",
    [
        (1.0, 2.0, 0.5),
        (-4.0, 2.0, -2.0),
        (1.0, 0.0, None),
        (0.0, 0.0, None),
        (3.0, None, None),
        (None, 2.0, None),
    ],
)
def test_ratio(num, den, expected):
    assert run("new.sql", num, den) == [(1, expected)]


@pytest.mark.parametrize("num, den", [(1.0, 2.0), (1.0, 0.0), (0.0, 0.0), (3.0, None), (None, 2.0)])
def test_matches_old_query(num, den):
    assert run("new.sql", num, den) == run("old.sql", num, den)
