from pathlib import Path

import duckdb
import pytest

HERE = Path(__file__).parent


@pytest.fixture
def con():
    c = duckdb.connect()
    c.execute((HERE / "schema.sql").read_text())
    c.execute("""
        insert into orders values
          (1, 1,    '2024-01-01', 10, 'x'),
          (2, 1,    '2024-03-01', 20, 'x'),
          (3, 1,    '2024-03-01',  5, 'y'),
          (4, 2,    '2024-02-01',  7, 'x'),
          (5, NULL, '2024-05-01',  1, 'x'),
          (6, NULL, '2024-06-01',  2, 'x'),
          (7, 3,    NULL,          2, 'x'),
          (8, 3,    '2024-01-01',  4, 'x')
    """)
    yield c
    c.close()


def run(con, name):
    return con.execute((HERE / name).read_text()).fetchall()


def test_single_statement():
    assert len(duckdb.extract_statements((HERE / "new.sql").read_text())) == 1


def test_keeps_latest_per_customer_and_unmatched_rows(con):
    ids = sorted(r[0] for r in run(con, "new.sql"))
    # 1 and 2 are beaten by 3 (same date, higher id); 3 is latest for customer 1;
    # NULL-customer rows and NULL-date rows are always kept by the original query.
    assert ids == [3, 4, 5, 6, 7, 8]


def test_same_rows_as_old(con):
    assert sorted(run(con, "new.sql")) == sorted(run(con, "old.sql"))


def test_empty_table():
    c = duckdb.connect()
    c.execute((HERE / "schema.sql").read_text())
    assert run(c, "new.sql") == []
    c.close()
