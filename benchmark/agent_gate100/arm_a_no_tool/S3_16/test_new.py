import pathlib

import duckdb

HERE = pathlib.Path(__file__).parent

DATA = """
insert into emp values
 (1,  'A', 100),
 (2,  'A',  90),
 (3,  'A',  90),
 (4,  'A',  80),
 (5,  'A',  70),
 (6,  'A',  60),
 (7,  'B',  50),
 (8,  'B',  40),
 (9,  'A',  NULL),
 (10, NULL, 75),
 (11, 'C', 100),
 (12, 'C', 100),
 (13, 'C', 100),
 (14, 'C', 100),
 (15, 'C',  50);
"""


def connect(data_sql):
    con = duckdb.connect()
    con.execute((HERE / "schema.sql").read_text())
    con.execute(data_sql)
    return con


def run(con, name):
    return con.execute((HERE / name).read_text()).fetchall()


def test_top3_ids():
    con = connect(DATA)
    ids = sorted(r[0] for r in run(con, "new.sql"))
    # A: 100, 90, 90 (80 has three higher salaries, so it is out)
    # B: both rows; C: four tied at 100 kept, 50 out; NULL dept and NULL salary kept
    assert ids == [1, 2, 3, 7, 8, 9, 10, 11, 12, 13, 14]


def test_matches_original_query():
    con = connect(DATA)
    assert sorted(run(con, "new.sql")) == sorted(run(con, "old.sql"))


def test_empty_table():
    con = connect("")
    assert run(con, "new.sql") == []
