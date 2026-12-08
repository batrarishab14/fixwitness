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
        insert into tbl values
          (1, 'g1', '2024-01-01 10:00:00', 1.0),
          (2, 'g1', '2024-01-01 11:00:00', 2.0),
          (3, 'g1', '2024-01-01 11:00:00', 3.0),
          (4, 'g2', '2024-01-01 10:00:00', 5.0)
    """)
    yield c
    c.close()


def run(con, name):
    return con.execute((HERE / name).read_text()).fetchall()


def test_single_statement():
    assert len(duckdb.extract_statements((HERE / "new.sql").read_text())) == 1


def test_running_sum_per_group_including_peers(con):
    got = {r[0]: r[3] for r in run(con, "new.sql")}
    # id 2 and 3 share ts, so both include each other's val
    assert got == {1: 1.0, 2: 6.0, 3: 6.0, 4: 5.0}


def test_same_rows_as_old(con):
    assert sorted(run(con, "new.sql")) == sorted(run(con, "old.sql"))


def test_empty_table():
    c = duckdb.connect()
    c.execute((HERE / "schema.sql").read_text())
    assert run(c, "new.sql") == []
    c.close()
