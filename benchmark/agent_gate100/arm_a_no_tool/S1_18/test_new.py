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


def test_identical_tables(con):
    rows = [(1, 10.0), (2, 20.0)]
    _insert(con, "orders_old", rows, 2)
    _insert(con, "orders_new", rows, 2)
    got = _run(con, "new.sql")
    assert [r[:3] for r in got] == [(True, True, 2)]
    assert float(got[0][3]) == 100.0


def test_mixed_with_duplicates_and_nulls(con):
    # distinct-row semantics: the duplicate (1, 10.0) counts once, NULL matches NULL
    _insert(con, "orders_old", [(1, 10.0), (1, 10.0), (2, 20.0), (3, None)], 2)
    _insert(con, "orders_new", [(2, 20.0), (3, None), (4, 40.0)], 2)
    got = _run(con, "new.sql")
    assert [r[:3] for r in got] == [(True, True, 2), (True, False, 1), (False, True, 1)]
    assert [float(r[3]) for r in got] == [50.0, 25.0, 25.0]


def test_both_empty(con):
    assert _run(con, "new.sql") == []


def test_disjoint_tables(con):
    _insert(con, "orders_old", [(1, 1.0)], 2)
    _insert(con, "orders_new", [(2, 2.0)], 2)
    got = _run(con, "new.sql")
    assert [r[:3] for r in got] == [(True, False, 1), (False, True, 1)]


@pytest.mark.parametrize("seed", range(25))
def test_matches_old_random(seed):
    rng = random.Random(seed)
    con = _fresh()
    old_rows = [(rng.choice([1, 2, 3, 4, None]), rng.choice([10.0, 20.0, None])) for _ in range(rng.randint(0, 12))]
    new_rows = [(rng.choice([1, 2, 3, 4, None]), rng.choice([10.0, 20.0, None])) for _ in range(rng.randint(0, 12))]
    _insert(con, "orders_old", old_rows, 2)
    _insert(con, "orders_new", new_rows, 2)
    _same_as_old(con)
    con.close()
