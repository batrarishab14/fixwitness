import datetime as dt
from pathlib import Path

import duckdb
import pytest

HERE = Path(__file__).resolve().parent
T1 = dt.datetime(2024, 1, 1, 10)
T2 = dt.datetime(2024, 2, 1, 10)
T3 = dt.datetime(2024, 3, 1, 10)

ROWS = [
    (1, T1, "a", "east"),
    (1, T2, "b", "east"),
    (1, T3, "c", "west"),
    (2, T2, "x", "north"),
    (3, T1, "y", "south"),
    (3, T2, "z", "south"),
]


@pytest.fixture
def con():
    c = duckdb.connect()
    c.execute((HERE / "schema.sql").read_text())
    c.executemany("insert into events values (?,?,?,?)", ROWS)
    yield c
    c.close()


def run(con, name):
    return con.execute((HERE / name).read_text()).fetchall()


def test_keeps_latest_row_per_id(con):
    got = {r[0]: r for r in run(con, "new.sql")}
    assert got[1] == (1, T3, "c", "west")
    assert got[2] == (2, T2, "x", "north")
    assert got[3] == (3, T2, "z", "south")


def test_one_row_per_id(con):
    ids = [r[0] for r in run(con, "new.sql")]
    assert sorted(ids) == [1, 2, 3]


def test_keeps_all_columns(con):
    cols = [d[0] for d in con.execute((HERE / "new.sql").read_text()).description]
    assert cols == ["id", "updated_at", "payload", "region"]


def test_matches_old_without_ties_or_nulls(con):
    old = sorted(con.execute((HERE / "old.sql").read_text()).fetchall(), key=repr)
    new = sorted(run(con, "new.sql"), key=repr)
    assert new == old


def test_null_payload_row_is_still_deduplicated():
    c = duckdb.connect()
    c.execute((HERE / "schema.sql").read_text())
    c.executemany(
        "insert into events values (?,?,?,?)",
        [(1, T1, None, "east"), (1, T2, None, "east")],
    )
    assert run(c, "new.sql") == [(1, T2, None, "east")]
    c.close()


def test_empty_table_gives_no_rows():
    c = duckdb.connect()
    c.execute((HERE / "schema.sql").read_text())
    assert run(c, "new.sql") == []
    c.close()


def test_single_statement():
    sql = (HERE / "new.sql").read_text().strip().rstrip(";")
    assert ";" not in sql
