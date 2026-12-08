import datetime as dt
from pathlib import Path

import duckdb
import pytest

HERE = Path(__file__).resolve().parent
D = dt.date

ROWS = [
    # customer 1: valid chain, last record open-ended-ish but ordered
    (1, D(2024, 1, 1), D(2024, 2, 1), 10.0),
    (1, D(2024, 2, 1), D(2024, 3, 1), 10.0),
    (1, D(2024, 3, 15), D(2024, 4, 1), 10.0),
    # customer 2: first record overlaps the second -> error on first record
    (2, D(2024, 1, 1), D(2024, 3, 1), 10.0),
    (2, D(2024, 2, 1), D(2024, 4, 1), 10.0),
    # customer 3: zero-length period -> error
    (3, D(2024, 5, 1), D(2024, 5, 1), 10.0),
    # customer 4: open end date -> lower < upper is null -> error
    (4, D(2024, 6, 1), None, 10.0),
]

EXPECTED_ERRORS = {
    (2, D(2024, 1, 1), D(2024, 3, 1)),
    (3, D(2024, 5, 1), D(2024, 5, 1)),
    (4, D(2024, 6, 1), None),
}


@pytest.fixture
def con():
    c = duckdb.connect()
    c.execute((HERE / "schema.sql").read_text())
    c.executemany("insert into subscription_periods values (?,?,?,?)", ROWS)
    yield c
    c.close()


def run(con, name):
    return con.execute((HERE / name).read_text()).fetchall()


def test_error_rows_are_exactly_the_invalid_periods(con):
    got = {(r[0], r[1], r[2]) for r in run(con, "new.sql")}
    assert got == EXPECTED_ERRORS


def test_matches_old_error_rows(con):
    old = {(r[0], r[1], r[2]) for r in run(con, "old.sql")}
    new = {(r[0], r[1], r[2]) for r in run(con, "new.sql")}
    assert new == old


def test_calc_columns_are_gone(con):
    cols = [d[0] for d in con.execute((HERE / "new.sql").read_text()).description]
    assert "lower_bound_less_than_upper_bound" not in cols
    assert cols == [
        "partition_by_col", "lower_bound", "upper_bound",
        "next_lower_bound", "is_last_record",
    ]


def test_no_errors_when_all_valid():
    c = duckdb.connect()
    c.execute((HERE / "schema.sql").read_text())
    c.executemany(
        "insert into subscription_periods values (?,?,?,?)",
        [(1, D(2024, 1, 1), D(2024, 2, 1), 1.0), (1, D(2024, 2, 1), D(2024, 3, 1), 1.0)],
    )
    assert run(c, "new.sql") == []
    c.close()


def test_single_statement():
    sql = (HERE / "new.sql").read_text().strip().rstrip(";")
    assert ";" not in sql
