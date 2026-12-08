import pathlib

import duckdb

HERE = pathlib.Path(__file__).parent

DATA = """
insert into activity values
 (1, '2024-01-05'), (1, '2024-02-10'), (1, '2024-03-01'),
 (2, '2024-01-20'), (2, '2024-01-25'),
 (3, '2023-12-31');
"""


def connect(data_sql):
    con = duckdb.connect()
    con.execute((HERE / "schema.sql").read_text())
    con.execute(data_sql)
    return con


def run(con, name):
    return con.execute((HERE / name).read_text()).fetchall()


def test_cohort_table_values():
    con = connect(DATA)
    rows = [(str(c)[:10], n, u) for c, n, u in run(con, "new.sql")]
    assert rows == [
        ("2023-12-01", 0, 1),
        ("2024-01-01", 0, 2),
        ("2024-01-01", 1, 1),
        ("2024-01-01", 2, 1),
    ]


def test_matches_original_query():
    con = connect(DATA)
    assert run(con, "new.sql") == run(con, "old.sql")


def test_empty_table():
    con = connect("")
    assert run(con, "new.sql") == []
