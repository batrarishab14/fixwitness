import pathlib

import duckdb

HERE = pathlib.Path(__file__).parent

CUSTOMERS = [
    (1, "Ann", None, None, None),
    (2, "Bob", None, None, None),
    (3, "Cy", None, None, None),
    (4, "Di", None, None, None),
]


def run(sql_name, order_customer_ids):
    con = duckdb.connect()
    con.execute((HERE / "schema.sql").read_text())
    for r in CUSTOMERS:
        con.execute("insert into customers values (?, ?, ?, ?, ?)", list(r))
    for i, cid in enumerate(order_customer_ids, start=1):
        con.execute(
            "insert into orders values (?, ?, 'placed', 1.0, '2024-01-01')", [i, cid]
        )
    return sorted(con.execute((HERE / sql_name).read_text()).fetchall())


def test_customers_without_orders():
    assert run("new.sql", [1, 2, 2]) == [(3, "Cy"), (4, "Di")]


def test_all_customers_have_orders():
    assert run("new.sql", [1, 2, 3, 4]) == []


def test_no_orders_returns_all_customers():
    assert run("new.sql", []) == [(1, "Ann"), (2, "Bob"), (3, "Cy"), (4, "Di")]


def test_null_customer_id_in_orders_does_not_hide_customers():
    # NOT IN would return nothing here; NOT EXISTS does not have that pitfall.
    assert run("new.sql", [1, None]) == [(2, "Bob"), (3, "Cy"), (4, "Di")]


def test_matches_old_query_without_nulls():
    assert run("new.sql", [1, 3]) == run("old.sql", [1, 3])
