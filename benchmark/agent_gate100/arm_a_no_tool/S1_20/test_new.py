import os
import random
from datetime import datetime, timedelta
from decimal import Decimal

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


def test_keeps_only_first_day_orders_per_customer(con):
    _insert(con, "raw_orders", [
        ("o1", "s1", "c1", 1000, 0, 1000, datetime(2024, 1, 5, 10)),
        ("o2", "s1", "c1", 2000, 0, 2000, datetime(2024, 1, 5, 15)),  # same first day, kept
        ("o3", "s1", "c1", 500, 0, 500, datetime(2024, 1, 7, 9)),     # later day, dropped
        ("o4", "s2", "c2", 300, 0, 300, datetime(2024, 2, 1, 12)),
        ("o5", "s2", None, 400, 0, 400, datetime(2024, 1, 1, 12)),    # null customer, dropped
        ("o6", "s2", "c3", 400, 0, 400, None),                        # null timestamp, dropped
    ], 7)
    assert set(_run(con, "new.sql")) == {
        ("o1", "c1", datetime(2024, 1, 5), Decimal("10.00")),
        ("o2", "c1", datetime(2024, 1, 5), Decimal("20.00")),
        ("o4", "c2", datetime(2024, 2, 1), Decimal("3.00")),
    }


@pytest.mark.parametrize("seed", range(25))
def test_matches_old_random(seed):
    rng = random.Random(seed)
    con = _fresh()
    rows = []
    for i in range(rng.randint(0, 40)):
        ts = None if rng.random() < 0.1 else datetime(2024, 1, 1) + timedelta(hours=rng.randint(0, 96))
        rows.append((f"o{i}", "s1", rng.choice(["c1", "c2", "c3", None]), 0, 0, rng.randint(0, 5000), ts))
    _insert(con, "raw_orders", rows, 7)
    _same_as_old(con)
    con.close()
