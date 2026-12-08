from pathlib import Path

import duckdb
import pytest

HERE = Path(__file__).resolve().parent


def make(a_ids, b_ids):
    c = duckdb.connect()
    c.execute((HERE / "schema.sql").read_text())
    for i in a_ids:
        c.execute("insert into orders_a values (?)", [i])
    for i in b_ids:
        c.execute("insert into orders_b values (?)", [i])
    return c


def run(con, name):
    return con.execute((HERE / name).read_text()).fetchall()


def test_equal_counts_give_zero_diff():
    c = make([1, 2, 3], [4, 5, 6])
    assert run(c, "new.sql") == [(3, 3, 0)]
    c.close()


def test_unequal_counts_give_absolute_diff():
    c = make([1, 2, 3], [1, 2, 3, 4, 5])
    assert run(c, "new.sql") == [(3, 5, 2)]
    c.close()


def test_diff_is_absolute_in_either_direction():
    c = make([1, 2, 3, 4, 5], [1])
    assert run(c, "new.sql") == [(5, 1, 4)]
    c.close()


def test_one_side_empty_matches_old_semantics():
    c = make([], [1, 2])
    new = run(c, "new.sql")
    old = run(c, "old.sql")
    assert new == [(0, 2, 2)]
    assert old[0][-1] == 2  # old reports diff_count 2 as well
    c.close()


def test_both_empty_returns_single_zero_row():
    c = make([], [])
    assert run(c, "new.sql") == [(0, 0, 0)]
    c.close()


def test_single_statement():
    sql = (HERE / "new.sql").read_text().strip().rstrip(";")
    assert ";" not in sql
