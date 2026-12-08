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


def test_explicit_expectations(con):
    d = date
    _insert(con, "my_data", [
        (1, "abc", "def", "x", None, d(2024, 3, 1), d(2024, 1, 1)),   # exp date used
        (2, "abc", "ghi", "y", None, None, d(2024, 1, 10)),           # start + 7
        (3, "abc", "def", "z", d(2024, 2, 2), None, d(2024, 1, 1)),   # cancellation kept
        (4, "xyz", "def", "w", None, None, d(2024, 1, 1)),            # filtered out (field_1)
        (5, "abc", "jkl", "v", None, None, d(2024, 1, 1)),            # filtered out (field_2)
        (6, "abc", "def", "u", None, None, d(2024, 1, 1)),            # no some_cte rows
    ], 7)
    _insert(con, "some_cte", [
        (1, 5, 3), (1, 7, 9), (2, 4, 1), (3, None, 2), (4, 100, 100), (9, 1, 1),
    ], 3)
    assert set(_run(con, "new.sql")) == {
        ("abc", "def", "x", d(2024, 3, 1), 12, 9),
        ("abc", "ghi", "y", d(2024, 1, 17), 4, 1),
        ("abc", "def", "z", d(2024, 2, 2), None, 2),
        ("abc", "def", "u", d(2024, 1, 8), None, None),
    }


@pytest.mark.parametrize("seed", range(25))
def test_matches_old_random(seed):
    rng = random.Random(seed)
    con = _fresh()

    def maybe_date():
        return None if rng.random() < 0.3 else date(2024, 1, 1) + timedelta(days=rng.randint(0, 60))

    my_rows = [
        (rng.randint(1, 8), rng.choice(["abc", "xyz"]), rng.choice(["def", "ghi", "jkl"]), "f",
         maybe_date(), maybe_date(), maybe_date())
        for _ in range(rng.randint(0, 25))
    ]
    some_rows = [
        (rng.choice([None, 1, 2, 3, 4, 5, 6, 7, 8]), rng.choice([None, 1, 2, 3, 4, 5, 9]),
         rng.choice([None, 0, 3, 5, 9]))
        for _ in range(rng.randint(0, 25))
    ]
    _insert(con, "my_data", my_rows, 7)
    _insert(con, "some_cte", some_rows, 3)
    _same_as_old(con)
    con.close()
