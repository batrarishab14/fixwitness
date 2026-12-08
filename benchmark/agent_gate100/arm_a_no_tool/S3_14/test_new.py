import pathlib

import duckdb

HERE = pathlib.Path(__file__).parent

DATA = """
insert into subscriptions values
 (1, 1, 'basic', 100, '2022-06-01', '2023-03-01'),
 (2, 2, 'pro',    50, '2023-02-01', NULL),
 (3, 3, 'basic',  20, '2024-12-01', NULL),
 (4, 4, 'basic',  10, '2022-01-01', '2022-06-01');
"""


def connect(data_sql):
    con = duckdb.connect()
    con.execute((HERE / "schema.sql").read_text())
    con.execute(data_sql)
    return con


def run(con, name):
    return con.execute((HERE / name).read_text()).fetchall()


def test_mrr_values():
    con = connect(DATA)
    got = {str(m)[:10]: mrr for m, mrr in run(con, "new.sql")}
    assert got["2023-01-01"] == 100          # only sub 1
    assert got["2023-02-01"] == 150          # sub 1 + sub 2
    assert got["2023-03-01"] == 50           # sub 1 ended on 2023-03-01 (exclusive)
    assert got["2024-11-01"] == 50           # sub 2 only
    assert got["2024-12-01"] == 70           # sub 2 + sub 3
    assert min(got) == "2023-01-01" and max(got) == "2024-12-01"
    assert len(got) == 24


def test_matches_original_query():
    con = connect(DATA)
    assert run(con, "new.sql") == run(con, "old.sql")


def test_no_subscriptions_gives_no_rows():
    con = connect("")
    assert run(con, "new.sql") == []
