import pathlib

import duckdb

HERE = pathlib.Path(__file__).parent


def run(sql_name, rows=((1, 1.0, 2.0, 3.0), (2, None, 5.0, None))):
    con = duckdb.connect()
    con.execute((HERE / "schema.sql").read_text())
    for r in rows:
        con.execute("insert into t values (?, ?, ?, ?)", list(r))
    return con.execute((HERE / sql_name).read_text()).fetchall()


def norm(rows):
    return sorted(rows, key=lambda r: tuple(str(x) for x in r))


def test_one_row_per_id_and_column():
    rows = run("new.sql")
    assert norm(rows) == norm([
        (1, "a", 1.0), (1, "b", 2.0), (1, "c", 3.0),
        (2, "a", None), (2, "b", 5.0), (2, "c", None),
    ])


def test_nulls_are_kept_like_union_all():
    assert len(run("new.sql")) == 6


def test_matches_old_query():
    assert norm(run("new.sql")) == norm(run("old.sql"))


def test_no_rows_for_empty_table():
    assert run("new.sql", rows=()) == []
