import datetime as dt
from pathlib import Path

import duckdb
import pytest

HERE = Path(__file__).resolve().parent
D = dt.date

ROWS = [
    # date_month, customer_id, mrr, is_active, first, last, is_first_month, is_last_month
    (D(2024, 1, 15), 1, 100.0, 1, D(2024, 1, 15), D(2024, 1, 15), 1, 1),
    (D(2024, 1, 31), 2, 50.0, 1, D(2023, 6, 1), D(2024, 1, 31), 0, 1),
    (D(2024, 3, 10), 3, 0.0, 0, D(2023, 1, 1), D(2024, 2, 1), 0, 0),  # not last month: excluded
    (D(2024, 4, 30), 4, 70.0, 1, D(2024, 4, 1), D(2024, 4, 30), 0, 1),
]


@pytest.fixture
def con():
    c = duckdb.connect()
    c.execute((HERE / "schema.sql").read_text())
    c.executemany("insert into customer_revenue_by_month values (?,?,?,?,?,?,?,?)", ROWS)
    yield c
    c.close()


def run(con, name):
    return con.execute((HERE / name).read_text()).fetchall()


def test_shifts_last_month_forward_one_month(con):
    got = {cid: d for d, cid, *_ in run(con, "new.sql")}
    assert got[1] == D(2024, 2, 15)
    assert got[4] == D(2024, 5, 30)


def test_month_end_clamps_like_old(con):
    got = {cid: d for d, cid, *_ in run(con, "new.sql")}
    assert got[2] == D(2024, 2, 29)


def test_only_last_month_rows_are_kept(con):
    ids = sorted(cid for _, cid, *_ in run(con, "new.sql"))
    assert ids == [1, 2, 4]


def test_output_flags_and_mrr(con):
    for _, _, mrr, is_active, first, last, is_first, is_last in run(con, "new.sql"):
        assert mrr == 0
        assert is_active is False
        assert is_first is False
        assert is_last is False
    firsts = {cid: f for _, cid, _, _, f, *_ in run(con, "new.sql")}
    assert firsts[2] == D(2023, 6, 1)


def test_matches_old_output(con):
    old = sorted(con.execute((HERE / "old.sql").read_text()).fetchall(), key=repr)
    new = sorted(run(con, "new.sql"), key=repr)
    assert new == old


def test_empty_input_gives_no_rows():
    c = duckdb.connect()
    c.execute((HERE / "schema.sql").read_text())
    assert run(c, "new.sql") == []
    c.close()


def test_single_statement():
    sql = (HERE / "new.sql").read_text().strip().rstrip(";")
    assert ";" not in sql
