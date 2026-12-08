from pathlib import Path

import duckdb
import pytest

HERE = Path(__file__).resolve().parent

ROWS = [
    (1, 1),
    (1, 2),
    (1, 4),   # gap after 2 -> error, previous 2
    (2, 5),   # first row of account 2 -> not an error
    (2, 6),
    (3, 1),   # first row of account 3 -> not an error
    (4, 2),
    (4, 2),   # duplicate seq -> error (previous 2, seq 2)
]


@pytest.fixture
def con():
    c = duckdb.connect()
    c.execute((HERE / "schema.sql").read_text())
    c.executemany("insert into invoices values (?,?)", ROWS)
    yield c
    c.close()


def run(con, name):
    return con.execute((HERE / name).read_text()).fetchall()


def test_reports_gaps_and_duplicates(con):
    got = sorted(run(con, "new.sql"), key=repr)
    assert got == [(1, 4, 2), (4, 2, 2)]


def test_first_row_per_account_is_not_an_error(con):
    accounts = {r[0] for r in run(con, "new.sql")}
    assert 2 not in accounts
    assert 3 not in accounts


def test_matches_old_output(con):
    old = sorted(run(con, "old.sql"), key=repr)
    new = sorted(run(con, "new.sql"), key=repr)
    assert new == old


def test_columns(con):
    cols = [d[0] for d in con.execute((HERE / "new.sql").read_text()).description]
    assert cols == ["account_id", "seq_no", "previous_seq_no"]


def test_single_statement():
    sql = (HERE / "new.sql").read_text().strip().rstrip(";")
    assert ";" not in sql
