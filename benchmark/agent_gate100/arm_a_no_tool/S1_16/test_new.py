import os
import random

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


def test_counts_per_region(con):
    _insert(con, "invoices", [
        (1, "east", "paid"), (2, "east", "paid"), (3, "east", "refunded"),
        (4, "west", "pending"), (5, "west", "pending"), (6, "west", "paid"),
        (7, None, "paid"), (8, "north", "other"),
    ], 3)
    assert set(_run(con, "new.sql")) == {
        ("east", 2, 1, 0),
        ("west", 1, 0, 2),
        (None, 1, 0, 0),
        ("north", 0, 0, 0),
    }


def test_empty_table_returns_no_rows(con):
    assert _run(con, "new.sql") == []


@pytest.mark.parametrize("seed", range(25))
def test_matches_old_random(seed):
    rng = random.Random(seed)
    con = _fresh()
    rows = [
        (i, rng.choice(["east", "west", None]), rng.choice(["paid", "refunded", "pending", "other"]))
        for i in range(rng.randint(0, 40))
    ]
    _insert(con, "invoices", rows, 3)
    _same_as_old(con)
    con.close()
