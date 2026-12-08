import datetime as dt
from pathlib import Path

import duckdb
import pytest

HERE = Path(__file__).resolve().parent
D = dt.date

PERIODS = [
    # customer_id, start_date, end_date, monthly_amount
    (1, D(2024, 1, 5), D(2024, 3, 10), 50.0),
    (1, D(2024, 3, 10), None, 80.0),
    (2, D(2024, 2, 1), D(2024, 4, 1), 30.0),
    (3, D(2024, 1, 1), D(2024, 1, 20), 10.0),
]
MONTHS = [(D(2024, m, 1),) for m in range(1, 7)]


@pytest.fixture
def con():
    c = duckdb.connect()
    c.execute((HERE / "schema.sql").read_text())
    c.executemany("insert into subscription_periods values (?,?,?,?)", PERIODS)
    c.executemany("insert into util_months values (?)", MONTHS)
    yield c
    c.close()


def run(con, name):
    return con.execute((HERE / name).read_text()).fetchall()


def by_key(rows):
    return {(r[0], r[1]): r for r in rows}


def test_matches_old_output(con):
    old = sorted(run(con, "old.sql"), key=repr)
    new = sorted(run(con, "new.sql"), key=repr)
    assert new == old


def test_column_shape(con):
    cols = [d[0] for d in con.execute((HERE / "new.sql").read_text()).description]
    assert cols == [
        "date_month", "customer_id", "mrr", "is_active",
        "first_active_month", "last_active_month", "is_first_month", "is_last_month",
    ]


def test_customer_one_months_and_mrr(con):
    rows = by_key(run(con, "new.sql"))
    # customer 1 month range is Jan 1 .. Mar 1 (exclusive, from max end_date Mar 10).
    # Jan 1 is before the first period starts (Jan 5), so mrr is 0; Feb 1 is billed at 50.
    assert rows[(D(2024, 1, 1), 1)][2] == 0
    assert rows[(D(2024, 1, 1), 1)][3] is False
    assert rows[(D(2024, 2, 1), 1)][2] == 50.0
    assert rows[(D(2024, 2, 1), 1)][3] is True
    assert (D(2024, 3, 1), 1) not in rows


def test_first_and_last_month_flags(con):
    rows = by_key(run(con, "new.sql"))
    # customer 1: first and last active month are both Feb 1
    assert rows[(D(2024, 2, 1), 1)][6] is True    # is_first_month
    assert rows[(D(2024, 2, 1), 1)][7] is True    # is_last_month
    assert rows[(D(2024, 1, 1), 1)][6] is False
    # customer 2 is billed Feb 1 and Mar 1 at 30
    assert rows[(D(2024, 2, 1), 2)][2] == 30.0
    assert rows[(D(2024, 2, 1), 2)][6] is True
    assert rows[(D(2024, 3, 1), 2)][2] == 30.0
    assert rows[(D(2024, 3, 1), 2)][7] is True


def test_customer_without_range_in_months_has_no_rows(con):
    # customer 3 starts and ends inside January, so no month start is >= Jan 1 and < Jan 1
    assert all(r[1] != 3 for r in run(con, "new.sql"))


def test_mrr_positive_iff_active(con):
    for r in run(con, "new.sql"):
        assert r[3] == (r[2] > 0)


def test_single_statement():
    sql = (HERE / "new.sql").read_text().strip().rstrip(";")
    assert ";" not in sql
