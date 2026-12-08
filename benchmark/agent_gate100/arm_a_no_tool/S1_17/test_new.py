import os
import random
from datetime import date, timedelta

import duckdb
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))


def _read(name):
    with open(os.path.join(HERE, name), encoding="utf-8") as f:
        return f.read()


def _fresh():
    con = duckdb.connect()
    con.execute(_read("schema.sql"))
    return con


def _run(con, name):
    return con.execute(_read(name)).fetchall()


def _insert(con, table, rows, n):
    if rows:
        con.executemany(f"insert into {table} values ({', '.join(['?'] * n)})", rows)


def _same_as_old(con):
    assert sorted(_run(con, "new.sql"), key=repr) == sorted(_run(con, "old.sql"), key=repr)


@pytest.fixture
def con():
    c = _fresh()
    yield c
    c.close()


def test_empty_table_gives_18_zero_months(con):
    rows = _run(con, "new.sql")
    assert len(rows) == 18
    assert rows[0] == (date(2018, 1, 1), 0)
    assert rows[-1] == (date(2019, 6, 1), 0)
    assert all(d.day == 1 for d, _ in rows)
    assert all(rows[i + 1][0] > rows[i][0] for i in range(len(rows) - 1))


def test_counts_land_in_correct_month(con):
    _insert(con, "raw_orders", [
        (1, 1, "2018-01-15", "paid"),
        (2, 2, "2018-01-31", "paid"),
        (3, 1, "2018-03-01", "paid"),
        (4, 3, "2019-06-30", "paid"),
        (5, 3, "2019-07-01", "paid"),  # outside range, excluded
        (6, 3, "2017-12-31", "paid"),  # outside range, excluded
    ], 4)
    got = dict(_run(con, "new.sql"))
    assert len(got) == 18
    assert got[date(2018, 1, 1)] == 2
    assert got[date(2018, 2, 1)] == 0
    assert got[date(2018, 3, 1)] == 1
    assert got[date(2019, 6, 1)] == 1
    assert sum(got.values()) == 4


@pytest.mark.parametrize("seed", range(25))
def test_matches_old_random(seed):
    rng = random.Random(seed)
    con = _fresh()
    base = date(2017, 11, 1)
    rows = [
        (i, 1, base + timedelta(days=rng.randint(0, 700)), "paid")
        for i in range(rng.randint(0, 40))
    ]
    _insert(con, "raw_orders", rows, 4)
    _same_as_old(con)
    con.close()
