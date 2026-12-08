import pathlib

import duckdb

HERE = pathlib.Path(__file__).parent

DATA = """
insert into orders values
 (1, 1,    '2024-01-01', 10, 'paid'),
 (2, 1,    '2024-01-02',  5, 'paid'),
 (3, 2,    '2024-01-03',  7, 'paid'),
 (4, 3,    '2024-01-04',  9, 'refunded'),
 (5, 4,    '2024-01-05',  1, 'pending'),
 (6, NULL, '2024-01-06',  2, 'paid');
"""


def connect(data_sql):
    con = duckdb.connect()
    con.execute((HERE / "schema.sql").read_text())
    con.execute(data_sql)
    return con


def run(con, name):
    return con.execute((HERE / name).read_text()).fetchall()


def test_distinct_paying_customers():
    # customers 1 and 2 paid; 3 and 4 did not; the NULL customer is not a buyer
    con = connect(DATA)
    assert run(con, "new.sql") == [(2,)]


def test_null_customer_is_not_counted():
    # the original subquery form counted the NULL customer as one buyer
    con = connect(DATA)
    assert run(con, "old.sql") == [(3,)]


def test_no_paid_orders():
    con = connect("")
    assert run(con, "new.sql") == [(0,)]
