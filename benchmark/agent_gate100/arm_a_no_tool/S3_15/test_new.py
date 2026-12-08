import pathlib

import duckdb

HERE = pathlib.Path(__file__).parent

DATA = """
insert into monthly_mrr values
 (1,    '2024-05-01', 100),
 (2,    '2024-05-01',  50),
 (3,    '2024-05-01',  30),
 (NULL, '2024-05-01',  99),
 (2,    '2024-06-01',  50),
 (NULL, '2024-06-01',  10);
"""


def connect(data_sql):
    con = duckdb.connect()
    con.execute((HERE / "schema.sql").read_text())
    con.execute(data_sql)
    return con


def run(con, name):
    return con.execute((HERE / name).read_text()).fetchall()


def test_churn_values():
    # customers 1 and 3 were in May and not in June; customer 2 stayed.
    # the NULL-customer May row is never counted.
    con = connect(DATA)
    assert run(con, "new.sql") == [(2, 130.0)]


def test_null_in_june_does_not_hide_churn():
    # the original NOT IN returns nothing when June contains a NULL customer_id
    con = connect(DATA)
    assert run(con, "old.sql") == [(0, None)]
    assert run(con, "new.sql") == [(2, 130.0)]


def test_no_may_rows():
    con = connect("")
    assert run(con, "new.sql") == [(0, None)]
