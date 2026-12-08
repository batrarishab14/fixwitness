import os
import random
from datetime import date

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
    d1, d2 = date(2024, 1, 1), date(2024, 1, 2)
    _insert(con, "orders", [
        (1, 1, "paid", 5.0, d1),
        (2, 1, "paid", 5.0, d1),
        (3, 1, "paid", 5.0, d1),
        (4, 1, "paid", 5.0, d2),        # only one order on d2, excluded
        (5, 2, "paid", 1.0, d1),
        (6, 2, "paid", 1.0, d1),
        (7, None, "paid", 1.0, d1),     # null customer groups together
        (8, None, "paid", 1.0, d1),
        (9, 3, "paid", 1.0, None),      # null date groups together
        (10, 3, "paid", 1.0, None),
    ], 5)
    assert set(_run(con, "new.sql")) == {
        (1, d1, 3),
        (2, d1, 2),
        (None, d1, 2),
        (3, None, 2),
    }


@pytest.mark.parametrize("seed", range(25))
def test_matches_old_random(seed):
    rng = random.Random(seed)
    con = _fresh()
    days = [date(2024, 1, 1), date(2024, 1, 2), date(2024, 1, 3), None]
    rows = [
        (i, rng.choice([1, 2, 3, None]), rng.choice(["paid", "cancelled"]), 1.0, rng.choice(days))
        for i in range(rng.randint(0, 30))
    ]
    _insert(con, "orders", rows, 5)
    _same_as_old(con)
    con.close()
