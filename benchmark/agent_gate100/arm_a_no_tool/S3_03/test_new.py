from pathlib import Path

import duckdb
import pytest

HERE = Path(__file__).parent


@pytest.fixture
def con():
    c = duckdb.connect()
    c.execute((HERE / "schema.sql").read_text())
    c.execute("""
        insert into users values
          (1,    'a@x', 'A1', '2024-01-01'),
          (2,    'a@x', 'A2', '2024-01-02'),
          (3,    'b@x', 'B1', '2024-01-03'),
          (4,    'a@x', 'A3', '2024-01-04'),
          (5,    NULL,  'N1', '2024-01-05'),
          (6,    NULL,  'N2', '2024-01-06'),
          (NULL, 'c@x', 'C0', '2024-01-07'),
          (7,    'c@x', 'C1', '2024-01-08')
    """)
    yield c
    c.close()


def run(con, name):
    return con.execute((HERE / name).read_text()).fetchall()


def test_single_statement():
    assert len(duckdb.extract_statements((HERE / "new.sql").read_text())) == 1


def test_returns_non_first_rows(con):
    ids = sorted(r[0] for r in run(con, "new.sql"))
    assert ids == [2, 4, 6]


def test_columns_are_all_user_columns(con):
    cur = con.execute((HERE / "new.sql").read_text())
    assert [d[0] for d in cur.description] == ["id", "email", "name", "created_at"]


def test_same_rows_as_old(con):
    assert sorted(run(con, "new.sql")) == sorted(run(con, "old.sql"))


def test_empty_table():
    c = duckdb.connect()
    c.execute((HERE / "schema.sql").read_text())
    assert run(c, "new.sql") == []
    c.close()
