from pathlib import Path

import duckdb
import pytest

HERE = Path(__file__).parent


@pytest.fixture
def con():
    c = duckdb.connect()
    c.execute((HERE / "schema.sql").read_text())
    c.execute("""
        insert into payments values
          (3, '2024-01-03', 20),
          (1, '2024-01-01', 10),
          (4, '2024-01-02',  1),
          (2, '2024-01-01',  5)
    """)
    yield c
    c.close()


def run(con, name):
    return con.execute((HERE / name).read_text()).fetchall()


def test_single_statement():
    assert len(duckdb.extract_statements((HERE / "new.sql").read_text())) == 1


def test_running_total_with_ties_in_order(con):
    rows = run(con, "new.sql")
    # ties on paid_on (ids 1 and 2) share the same running total
    assert [(r[0], r[3]) for r in rows] == [(1, 15), (2, 15), (4, 16), (3, 36)]


def test_same_rows_as_old(con):
    assert run(con, "new.sql") == run(con, "old.sql")


def test_empty_table():
    c = duckdb.connect()
    c.execute((HERE / "schema.sql").read_text())
    assert run(c, "new.sql") == []
    c.close()
