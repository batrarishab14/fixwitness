import pathlib

import duckdb

HERE = pathlib.Path(__file__).parent

DATA = """
insert into activity values
 (1, '2024-01-01'), (1, '2024-01-01'), (2, '2024-01-01'),
 (1, '2024-01-08'), (3, '2024-01-08'), (1, '2024-01-02');
"""


def connect(data_sql):
    con = duckdb.connect()
    con.execute((HERE / "schema.sql").read_text())
    con.execute(data_sql)
    return con


def run(con, name):
    return con.execute((HERE / name).read_text()).fetchall()


def test_retention_values():
    con = connect(DATA)
    rows = [(str(d)[:10], a, r) for d, a, r in run(con, "new.sql")]
    # 2024-01-01: users 1,2 active; user 1 back on 01-08 -> 1 retained
    # 2024-01-02: user 1 active; nothing on 01-09 -> 0
    # 2024-01-08: users 1,3 active; nothing on 01-15 -> 0
    assert rows == [("2024-01-01", 2, 1), ("2024-01-02", 1, 0), ("2024-01-08", 2, 0)]


def test_matches_original_query():
    con = connect(DATA)
    assert sorted(run(con, "new.sql")) == sorted(run(con, "old.sql"))


def test_empty_table():
    con = connect("")
    assert run(con, "new.sql") == []
