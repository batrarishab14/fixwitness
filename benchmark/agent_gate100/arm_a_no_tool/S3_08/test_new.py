from pathlib import Path

import duckdb
import pytest

HERE = Path(__file__).parent


@pytest.fixture
def con():
    c = duckdb.connect()
    c.execute((HERE / "schema.sql").read_text())
    c.execute("insert into seq values (12), (3), (9), (1), (6), (10), (5), (2), (8)")
    yield c
    c.close()


def run(con, name):
    return con.execute((HERE / name).read_text()).fetchall()


def test_single_statement():
    assert len(duckdb.extract_statements((HERE / "new.sql").read_text())) == 1


def test_consecutive_runs(con):
    assert run(con, "new.sql") == [(1, 3, 3), (5, 6, 2), (8, 10, 3), (12, 12, 1)]


def test_same_rows_as_old(con):
    assert run(con, "new.sql") == run(con, "old.sql")


def test_empty_table():
    c = duckdb.connect()
    c.execute((HERE / "schema.sql").read_text())
    assert run(c, "new.sql") == []
    c.close()
