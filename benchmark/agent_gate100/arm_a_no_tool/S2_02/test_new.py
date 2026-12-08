import os
import random
from datetime import date, datetime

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
    d = date(2024, 1, 1)
    ts = datetime(2020, 1, 1)
    _insert(con, "orders", [
        (1, 10, "paid", 5.0, d),
        (2, 11, "cancelled", 5.0, d),  # cancelled, excluded from left side
        (3, None, "paid", 5.0, d),     # null customer, excluded from left side
        (4, 12, "paid", 5.0, d),
        (5, 12, "paid", 5.0, d),       # 12 appears twice on the left and has no match
        (6, 13, "paid", 5.0, d),
    ], 5)
    _insert(con, "customers", [
        (10, "A", "a@x", "US", ts),
        (11, "B", "b@x", None, ts),    # null country, not on right side
        (12, "C", "c@x", None, ts),    # null country, not on right side
        (13, "D", "d@x", "DE", ts),
        (None, "E", "e@x", "FR", ts),
    ], 5)
    assert sorted(_run(con, "new.sql")) == [(12,), (12,)]


@pytest.mark.parametrize("seed", range(25))
def test_matches_old_random(seed):
    rng = random.Random(seed)
    con = _fresh()
    d = date(2024, 1, 1)
    orders = [
        (i, rng.choice([1, 2, 3, 4, 5, 6, None]), rng.choice(["paid", "cancelled"]), 1.0, d)
        for i in range(rng.randint(0, 20))
    ]
    customers = [
        (rng.choice([1, 2, 3, 4, 5, 6, None]), "n", "e", rng.choice(["US", None]), datetime(2020, 1, 1))
        for _ in range(rng.randint(0, 10))
    ]
    _insert(con, "orders", orders, 5)
    _insert(con, "customers", customers, 5)
    _same_as_old(con)
    con.close()
