from datetime import date
from pathlib import Path

import duckdb
import pytest

HERE = Path(__file__).parent


@pytest.fixture
def con():
    c = duckdb.connect()
    c.execute((HERE / "schema.sql").read_text())
    c.execute("""
        insert into logins values
          (1, '2024-01-01'),
          (1, '2024-01-02'),
          (1, '2024-01-03'),
          (1, '2024-01-05'),
          (1, '2024-01-06'),
          (2, '2024-01-01')
    """)
    yield c
    c.close()


def run(con, name):
    return con.execute((HERE / name).read_text()).fetchall()


def test_single_statement():
    assert len(duckdb.extract_statements((HERE / "new.sql").read_text())) == 1


def test_streaks(con):
    assert sorted(run(con, "new.sql")) == sorted([
        (1, date(2024, 1, 1), date(2024, 1, 3), 3),
        (1, date(2024, 1, 5), date(2024, 1, 6), 2),
        (2, date(2024, 1, 1), date(2024, 1, 1), 1),
    ])


def test_same_rows_as_old(con):
    assert sorted(run(con, "new.sql")) == sorted(run(con, "old.sql"))


def test_empty_table():
    c = duckdb.connect()
    c.execute((HERE / "schema.sql").read_text())
    assert run(c, "new.sql") == []
    c.close()
