from pathlib import Path

import duckdb
import pytest

HERE = Path(__file__).parent


@pytest.fixture
def con():
    c = duckdb.connect()
    c.execute((HERE / "schema.sql").read_text())
    c.execute("insert into seq values (10), (3), (1), (6), (8), (2), (5)")
    yield c
    c.close()


def run(con, name):
    return con.execute((HERE / name).read_text()).fetchall()


def test_single_statement():
    assert len(duckdb.extract_statements((HERE / "new.sql").read_text())) == 1


def test_gap_starts(con):
    # gaps after 3 (4), after 6 (7), after 8 (9); the max id 10 is not a gap start
    assert sorted(r[0] for r in run(con, "new.sql")) == [4, 7, 9]


def test_same_rows_as_old(con):
    assert sorted(run(con, "new.sql")) == sorted(run(con, "old.sql"))


def test_single_row_has_no_gaps():
    c = duckdb.connect()
    c.execute((HERE / "schema.sql").read_text())
    c.execute("insert into seq values (7)")
    assert run(c, "new.sql") == []
    c.close()


def test_empty_table():
    c = duckdb.connect()
    c.execute((HERE / "schema.sql").read_text())
    assert run(c, "new.sql") == []
    c.close()
