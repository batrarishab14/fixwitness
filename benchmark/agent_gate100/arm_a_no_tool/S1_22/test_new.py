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
    _insert(con, "stg_orders", [
        (1, 10, d(2024, 1, 1)),
        (2, 11, d(2024, 1, 2)),
        (3, 12, d(2024, 1, 3)),
        (4, 13, d(2024, 1, 4)),
    ], 3)
    _insert(con, "stg_payments", [
        (1, 1, "bank_transfer", "success", 100),
        (2, 1, "credit_card", "success", 50),
        (3, 1, "credit_card", "failed", 999),   # not success, excluded
        (4, 3, "bank_transfer", "failed", 40),  # not success, excluded
        (5, 4, "credit_card", "success", 30),
        (6, 4, "cash", "success", 20),          # counted in total only
        (7, 99, "credit_card", "success", 5),   # no matching order
    ], 5)
    assert set(_run(con, "new.sql")) == {
        (1, 10, d(2024, 1, 1), 150, 100, 50),
        (2, 11, d(2024, 1, 2), 0, 0, 0),
        (3, 12, d(2024, 1, 3), 0, 0, 0),
        (4, 13, d(2024, 1, 4), 50, 0, 30),
    }


@pytest.mark.parametrize("seed", range(25))
def test_matches_old_random(seed):
    rng = random.Random(seed)
    con = _fresh()
    base = date(2024, 1, 1)
    orders = [(i, rng.randint(1, 5), base + timedelta(days=rng.randint(0, 30)))
              for i in range(1, rng.randint(0, 10) + 1)]
    payments = [
        (i, rng.randint(1, 12), rng.choice(["bank_transfer", "credit_card", "cash"]),
         rng.choice(["success", "failed"]), rng.choice([None, 0, 25, 100, 500]))
        for i in range(rng.randint(0, 30))
    ]
    _insert(con, "stg_orders", orders, 3)
    _insert(con, "stg_payments", payments, 5)
    _same_as_old(con)
    con.close()
