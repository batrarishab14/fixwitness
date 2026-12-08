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
    cur = con.execute(_read(name))
    return cur.fetchall(), [c[0] for c in cur.description]


def _insert(con, table, rows, n):
    if rows:
        con.executemany(f"insert into {table} values ({', '.join(['?'] * n)})", rows)


@pytest.fixture
def con():
    c = _fresh()
    yield c
    c.close()


def test_latest_order_per_customer_with_rn_column(con):
    d = date
    _insert(con, "orders", [
        (1, 10, "paid", 5.0, d(2024, 1, 1)),
        (2, 10, "paid", 7.0, d(2024, 3, 1)),
        (3, 11, "refunded", 2.0, d(2024, 2, 1)),
        (4, 11, "paid", 9.0, d(2024, 1, 15)),
    ], 5)
    rows, cols = _run(con, "new.sql")
    assert set(rows) == {
        (2, 10, "paid", 7.0, d(2024, 3, 1), 1),
        (3, 11, "refunded", 2.0, d(2024, 2, 1), 1),
    }
    assert cols == ["order_id", "customer_id", "status", "amount", "order_date", "rn"]


@pytest.mark.parametrize("seed", range(25))
def test_matches_old_random(seed):
    rng = random.Random(seed)
    con = _fresh()
    rows = []
    oid = 0
    base = date(2024, 1, 1)
    for cust in [1, 2, 3, 4]:
        # distinct dates per customer so there are no ties for the top row
        for day in rng.sample(range(400), rng.randint(0, 5)):
            oid += 1
            rows.append((oid, cust, rng.choice(["paid", "refunded"]), float(rng.randint(1, 50)),
                         base + timedelta(days=day)))
    _insert(con, "orders", rows, 5)
    old_rows, old_cols = con.execute(_read("old.sql")).fetchall(), None
    new_rows, new_cols = _run(con, "new.sql")
    assert sorted(new_rows, key=repr) == sorted(old_rows, key=repr)
    assert new_cols == ["order_id", "customer_id", "status", "amount", "order_date", "rn"]
    con.close()
