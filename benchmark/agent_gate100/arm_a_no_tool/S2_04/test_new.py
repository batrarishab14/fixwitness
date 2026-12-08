import pathlib
from datetime import date

import duckdb

HERE = pathlib.Path(__file__).parent


def connect():
    con = duckdb.connect()
    con.execute((HERE / "schema.sql").read_text())
    return con


def run(con, name):
    return con.execute((HERE / name).read_text()).fetchall()


def norm(rows):
    return sorted(rows, key=lambda r: tuple(str(x) for x in r))


def fixture(con):
    con.execute(
        "insert into orders values "
        "(1, 10, 'completed', 5.0, '2024-01-01'), "
        "(2, 11, 'placed', 7.5, '2024-01-02'), "
        "(2, 11, 'placed', 7.5, '2024-01-02'), "
        "(3, 12, NULL, 1.0, NULL)"
    )
    con.execute(
        "insert into orders_new values "
        "(1, 10, 'completed', 5.0, '2024-01-01'), "
        "(2, 11, 'returned', 7.5, '2024-01-02'), "
        "(3, 12, NULL, 1.0, NULL), "
        "(4, 13, 'placed', 2.0, '2024-01-04')"
    )


def test_expected_diff_rows():
    con = connect()
    fixture(con)
    rows = run(con, "new.sql")
    assert norm(rows) == norm([
        ("only_in_a", 2, 11, "placed", 7.5, date(2024, 1, 2)),
        ("only_in_b", 2, 11, "returned", 7.5, date(2024, 1, 2)),
        ("only_in_b", 4, 13, "placed", 2.0, date(2024, 1, 4)),
    ])


def test_matches_old_query():
    con = connect()
    fixture(con)
    assert norm(run(con, "new.sql")) == norm(run(con, "old.sql"))


def test_identical_tables_give_no_rows():
    con = connect()
    con.execute("insert into orders values (1, 1, NULL, NULL, NULL), (1, 1, NULL, NULL, NULL)")
    con.execute("insert into orders_new values (1, 1, NULL, NULL, NULL)")
    assert run(con, "new.sql") == []
    assert run(con, "old.sql") == []


def test_empty_tables_give_no_rows():
    con = connect()
    assert run(con, "new.sql") == []


def test_null_on_one_side_is_a_difference():
    con = connect()
    con.execute("insert into orders values (5, 14, NULL, 1.0, '2024-01-05')")
    con.execute("insert into orders_new values (5, 14, 'x', 1.0, '2024-01-05')")
    rows = norm(run(con, "new.sql"))
    assert rows == norm([
        ("only_in_a", 5, 14, None, 1.0, date(2024, 1, 5)),
        ("only_in_b", 5, 14, "x", 1.0, date(2024, 1, 5)),
    ])
