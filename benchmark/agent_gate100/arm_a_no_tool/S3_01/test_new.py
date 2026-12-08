import pathlib

import duckdb

HERE = pathlib.Path(__file__).resolve().parent
SCHEMA = (HERE / "schema.sql").read_text()

ROWS = [
    (3, "a@x", "Alice2", "2024-03-01 00:00:00"),
    (1, "a@x", "Alice", "2024-01-01 00:00:00"),
    (2, "b@x", "Bob", "2024-02-01 00:00:00"),
    (4, None, "NoMail1", "2024-04-01 00:00:00"),
    (5, None, "NoMail2", "2024-05-01 00:00:00"),
    (6, "c@x", None, None),
]


def run(sql_name):
    con = duckdb.connect()
    con.execute(SCHEMA)
    con.executemany("insert into users values (?, ?, ?, ?)", ROWS)
    return con.execute((HERE / sql_name).read_text()).fetchall()


def test_single_statement():
    con = duckdb.connect()
    assert len(con.extract_statements((HERE / "new.sql").read_text())) == 1


def test_matches_old():
    assert sorted(run("new.sql"), key=str) == sorted(run("old.sql"), key=str)


def test_keeps_lowest_id_per_email():
    rows = {r[0] for r in run("new.sql")}
    # a@x -> id 1 kept, b@x -> 2, c@x -> 6; NULL emails are one group -> id 4
    assert rows == {1, 2, 4, 6}


def test_output_columns():
    rows = run("new.sql")
    assert all(len(r) == 4 for r in rows)
