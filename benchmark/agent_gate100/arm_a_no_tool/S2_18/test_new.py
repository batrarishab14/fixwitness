import pathlib

import duckdb

HERE = pathlib.Path(__file__).resolve().parent
SCHEMA = (HERE / "schema.sql").read_text()


def run(sql_name, orders, customers):
    con = duckdb.connect()
    con.execute(SCHEMA)
    con.executemany("insert into orders values (?, ?, ?, ?, ?)", orders)
    con.executemany("insert into customers values (?, ?, ?, ?, ?)", customers)
    return con.execute((HERE / sql_name).read_text()).fetchall()


def test_single_statement():
    con = duckdb.connect()
    assert len(con.extract_statements((HERE / "new.sql").read_text())) == 1


ORDERS = [
    (1, 10, "completed", 5.0, None),
    (2, 10, "completed", 6.0, None),  # duplicate customer, must be returned once
    (3, 20, "pending", 7.0, None),
    (4, 30, "completed", 8.0, None),
    (5, 40, "completed", 9.0, None),
    (6, None, "completed", 1.0, None),
    (7, None, "completed", 2.0, None),
]
CUSTOMERS = [
    (10, "a", "a@x", "US", None),
    (10, "a dup", "a2@x", "US", None),  # duplicate customer row
    (20, "b", "b@x", "US", None),
    (30, "c", "c@x", "CA", None),
    (40, "d", "d@x", "US", None),
    (None, "n", "n@x", "US", None),
]


def test_matches_old():
    new = run("new.sql", ORDERS, CUSTOMERS)
    old = run("old.sql", ORDERS, CUSTOMERS)
    assert sorted(new, key=str) == sorted(old, key=str)


def test_expected_customers():
    rows = run("new.sql", ORDERS, CUSTOMERS)
    # 10 has a completed order and US country; 20 is US but pending only;
    # 30 is CA; 40 is US and completed.
    assert sorted(r[0] for r in rows if r[0] is not None) == [10, 40]


def test_null_customer_id_matches_like_intersect():
    # INTERSECT treats NULL as equal to NULL, so the NULL key is kept.
    rows = run("new.sql", ORDERS, CUSTOMERS)
    assert (None,) in rows
    assert len(rows) == 3
