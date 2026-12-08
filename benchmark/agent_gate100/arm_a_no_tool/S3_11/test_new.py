from datetime import datetime
from pathlib import Path

import duckdb
import pytest

HERE = Path(__file__).parent


@pytest.fixture
def con():
    c = duckdb.connect()
    c.execute((HERE / "schema.sql").read_text())
    c.execute("""
        insert into events values
          (1, '2024-01-01 10:00:00', 'a'),
          (1, '2024-01-01 10:10:00', 'b'),
          (1, '2024-01-01 10:50:00', 'c'),
          (1, '2024-01-01 11:30:00', 'd'),
          (2, '2024-01-01 09:00:00', 'e'),
          (2, '2024-01-01 09:30:00', 'f'),
          (3, '2024-01-01 12:00:00', 'g'),
          (3, '2024-01-01 12:00:00', 'h')
    """)
    yield c
    c.close()


def run(con, name):
    return con.execute((HERE / name).read_text()).fetchall()


def test_single_statement():
    assert len(duckdb.extract_statements((HERE / "new.sql").read_text())) == 1


def test_sessions_split_on_gaps_over_30_minutes(con):
    d = lambda h, m: datetime(2024, 1, 1, h, m)
    assert sorted(run(con, "new.sql")) == sorted([
        (1, 1, d(10, 0), d(10, 10), 2),
        (1, 2, d(10, 50), d(10, 50), 1),
        (1, 3, d(11, 30), d(11, 30), 1),
        (2, 1, d(9, 0), d(9, 30), 2),   # exactly 30 minutes stays in the session
        (3, 1, d(12, 0), d(12, 0), 2),  # tied timestamps stay in the same session
    ])


def test_same_rows_as_old(con):
    assert sorted(run(con, "new.sql")) == sorted(run(con, "old.sql"))


def test_empty_table():
    c = duckdb.connect()
    c.execute((HERE / "schema.sql").read_text())
    assert run(c, "new.sql") == []
    c.close()
