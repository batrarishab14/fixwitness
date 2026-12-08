import pathlib

import duckdb

HERE = pathlib.Path(__file__).resolve().parent
SCHEMA = (HERE / "schema.sql").read_text()

ROWS = [
    (1, 10, 5.0),
    (2, 10, 7.0),
    (3, 10, 100.0),
    (4, 20, 3.5),
    (5, 20, 4.5),
    (6, 30, None),
    (7, 30, 8.0),
    (8, 40, 1.0),
    (9, 40, 2.0),
    (10, 40, 9.0),
    (11, 40, 1000.0),
    (12, 50, None),
]


def run(sql_name):
    con = duckdb.connect()
    con.execute(SCHEMA)
    con.executemany(
        "insert into orders (order_id, customer_id, amount) values (?, ?, ?)",
        ROWS,
    )
    return con.execute((HERE / sql_name).read_text()).fetchall()


def test_single_statement():
    con = duckdb.connect()
    assert len(con.extract_statements((HERE / "new.sql").read_text())) == 1


def test_matches_old():
    assert sorted(run("new.sql"), key=str) == sorted(run("old.sql"), key=str)


def test_known_medians():
    result = dict(run("new.sql"))
    assert result[10] == 7.0  # median of 5, 7, 100
    assert result[20] == 4.0  # median of 3.5, 4.5
    assert result[30] == 8.0  # NULL ignored
    assert result[40] == 5.5  # median of 1, 2, 9, 1000 is (2 + 9) / 2
    assert result[50] is None  # all NULL


def test_one_row_per_customer():
    rows = run("new.sql")
    assert len(rows) == len({r[0] for r in rows}) == 5
