import pathlib

import duckdb

HERE = pathlib.Path(__file__).parent

DATA = """
insert into web_events values
 (1, '2024-01-01 10:00'),
 (1, '2024-01-01 10:00'),
 (2, '2024-01-02 11:00');
insert into app_events values
 (1, '2024-01-01 10:00'),
 (3, '2024-01-03 09:00');
"""


def connect(data_sql):
    con = duckdb.connect()
    con.execute((HERE / "schema.sql").read_text())
    con.execute(data_sql)
    return con


def run(con, name):
    return con.execute((HERE / name).read_text()).fetchall()


def test_all_rows_kept_including_duplicates():
    con = connect(DATA)
    rows = sorted((u, str(t)) for u, t in run(con, "new.sql"))
    assert rows == [
        (1, "2024-01-01 10:00:00"),
        (1, "2024-01-01 10:00:00"),
        (1, "2024-01-01 10:00:00"),
        (2, "2024-01-02 11:00:00"),
        (3, "2024-01-03 09:00:00"),
    ]


def test_union_would_have_removed_duplicates():
    # UNION (old) returns 3 distinct rows; UNION ALL keeps all 5
    con = connect(DATA)
    assert len(run(con, "old.sql")) == 3
    assert len(run(con, "new.sql")) == 5


def test_empty_tables():
    con = connect("")
    assert run(con, "new.sql") == []
