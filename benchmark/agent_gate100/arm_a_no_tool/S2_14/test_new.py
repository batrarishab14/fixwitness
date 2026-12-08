import pathlib

import duckdb
import pytest

HERE = pathlib.Path(__file__).resolve().parent
SCHEMA = (HERE / "schema.sql").read_text()


def run(sql_name, amounts):
    con = duckdb.connect()
    con.execute(SCHEMA)
    con.executemany(
        "insert into orders (order_id, amount) values (?, ?)",
        [(i, a) for i, a in enumerate(amounts)],
    )
    return con.execute((HERE / sql_name).read_text()).fetchall()


def test_single_statement():
    con = duckdb.connect()
    assert len(con.extract_statements((HERE / "new.sql").read_text())) == 1


GRID = [round(i * 0.05 - 20, 2) for i in range(0, 4001)] + [None]


def test_matches_old_on_grid():
    assert sorted(run("new.sql", GRID)) == sorted(run("old.sql", GRID))


@pytest.mark.parametrize(
    "amount, expected",
    [
        (-50, 0),
        (-0.01, 0),
        (0, 1),
        (4.99, 1),
        (5, 1),  # 0.5 rounds to even (0) in old.sql's cast, so bucket 1
        (14.99, 2),
        (15, 3),  # 1.5 rounds to 2
        (25, 3),  # 2.5 rounds to even (2)
        (95, 11),
        (99.99, 11),
        (100, 11),
        (1000, 11),
        (None, None),
    ],
)
def test_known_buckets(amount, expected):
    rows = run("new.sql", [amount])
    assert rows[0][2] == expected
