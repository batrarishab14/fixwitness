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


def test_counts_each_table(con):
    _insert(con, "orders_old", [(1,), (2,), (3,)], 1)
    _insert(con, "orders_new", [(1,)], 1)
    rows = _run(con, "new.sql")
    assert len(rows) == 2
    assert set(rows) == {("orders_old", 3), ("orders_new", 1)}


def test_both_empty(con):
    assert set(_run(con, "new.sql")) == {("orders_old", 0), ("orders_new", 0)}


@pytest.mark.parametrize("seed", range(25))
def test_matches_old_random(seed):
    rng = random.Random(seed)
    con = _fresh()
    _insert(con, "orders_old", [(i,) for i in range(rng.randint(0, 20))], 1)
    _insert(con, "orders_new", [(i,) for i in range(rng.randint(0, 20))], 1)
    _same_as_old(con)
    con.close()
