import pathlib
from collections import Counter

import duckdb

HERE = pathlib.Path(__file__).resolve().parent
SCHEMA = (HERE / "schema.sql").read_text()

ORDERS = [
    (1, 1, "completed", 150.0, None),
    (2, 1, "completed", 150.0, None),  # same customer, duplicate expected
    (3, 2, "completed", 50.0, None),
    (4, 3, "completed", 101.0, None),
    (5, None, "completed", 500.0, None),
]
CUSTOMERS = [
    (1, "a", "a@x", "US", "2024-02-01 00:00:00"),
    (2, "b", "b@x", "US", "2023-12-31 23:59:59"),
    (3, "c", "c@x", "US", "2024-01-01 00:00:00"),
    (1, "a2", "a2@x", "US", "2025-01-01 00:00:00"),
]


def run(sql_name):
    con = duckdb.connect()
    con.execute(SCHEMA)
    con.executemany("insert into orders values (?, ?, ?, ?, ?)", ORDERS)
    con.executemany("insert into customers values (?, ?, ?, ?, ?)", CUSTOMERS)
    return con.execute((HERE / sql_name).read_text()).fetchall()


def test_single_statement():
    con = duckdb.connect()
    assert len(con.extract_statements((HERE / "new.sql").read_text())) == 1


def test_keeps_duplicates():
    rows = Counter(r[0] for r in run("new.sql"))
    # orders > 100: customer 1 (twice), 3, NULL; customers since 2024: 1, 1, 3
    assert rows[1] == 2 + 2
    assert rows[3] == 1 + 1
    assert rows[2] == 0
    assert rows[None] == 1


def test_is_union_all_of_both_branches():
    con = duckdb.connect()
    con.execute(SCHEMA)
    con.executemany("insert into orders values (?, ?, ?, ?, ?)", ORDERS)
    con.executemany("insert into customers values (?, ?, ?, ?, ?)", CUSTOMERS)
    expected = con.execute(
        "select customer_id from orders where amount > 100 "
        "union all select customer_id from customers "
        "where created_at >= timestamp '2024-01-01'"
    ).fetchall()
    assert Counter(run("new.sql")) == Counter(expected)


def test_no_dedup_vs_old():
    new = run("new.sql")
    old = run("old.sql")
    assert len(new) >= len(old)
    assert set(new) == set(old)
