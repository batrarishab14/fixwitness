import random
from pathlib import Path

import duckdb
import pandas as pd
import pandas.testing as pdt
import pytest

HERE = Path(__file__).resolve().parent
SCHEMA = (HERE / "schema.sql").read_text()
NEW_SQL = (HERE / "new.sql").read_text()
OLD_SQL = (HERE / "old.sql").read_text()


def _run(sql, customers, orders, payments):
    con = duckdb.connect()
    con.execute(SCHEMA)
    if customers:
        con.executemany("insert into raw_customers values (?, ?, ?)", customers)
    if orders:
        con.executemany("insert into raw_orders values (?, ?, ?, ?)", orders)
    if payments:
        con.executemany("insert into raw_payments values (?, ?, ?, ?)", payments)
    return con.execute(sql).df()


CUSTOMERS = [(1, "Ann", "Lee"), (2, "Bob", "Ray"), (3, "Cy", "Dee"), (4, "Dan", "Fox")]
ORDERS = [
    (1, 1, "2024-01-01", "placed"),
    (2, 1, "2024-02-01", "placed"),
    (3, 2, "2024-03-01", "placed"),
    (4, 9, "2024-03-05", "placed"),  # customer not in raw_customers
    (5, 4, "2024-04-01", "placed"),  # customer 4 has no payments
]
PAYMENTS = [
    (1, 1, "credit_card", 1000),
    (2, 2, "coupon", 250),
    (3, 3, "credit_card", 400),
    (4, 4, "coupon", 100),
]


def test_single_statement_and_no_customer_payments_cte():
    import duckdb as d
    assert len(d.extract_statements(NEW_SQL)) == 1
    assert "customer_payments" not in NEW_SQL


def test_explicit_lifetime_value():
    out = _run(NEW_SQL, CUSTOMERS, ORDERS, PAYMENTS).set_index("customer_id")
    assert out.loc[1, "customer_lifetime_value"] == 12.5
    assert out.loc[1, "number_of_orders"] == 2
    assert out.loc[2, "customer_lifetime_value"] == 4.0
    assert pd.isna(out.loc[3, "customer_lifetime_value"])  # no orders
    assert pd.isna(out.loc[4, "customer_lifetime_value"])  # orders but no payments


def test_matches_old_fixed_data():
    new = _run(NEW_SQL, CUSTOMERS, ORDERS, PAYMENTS).sort_values("customer_id").reset_index(drop=True)
    old = _run(OLD_SQL, CUSTOMERS, ORDERS, PAYMENTS).sort_values("customer_id").reset_index(drop=True)
    assert list(new.columns) == list(old.columns)
    pdt.assert_frame_equal(new, old, check_dtype=False)


def _random_data(seed):
    rnd = random.Random(seed)
    customers = [(i, f"f{i}", f"l{i}") for i in range(1, 9)]
    orders = [(i, rnd.randint(1, 10), f"2024-{rnd.randint(1, 12):02d}-{rnd.randint(1, 28):02d}", "placed")
              for i in range(1, 41)]
    payments = []
    pid = 1
    for o in orders:
        if rnd.random() < 0.3:
            continue
        for _ in range(rnd.randint(1, 3)):
            payments.append((pid, o[0], "credit_card", rnd.randint(1, 9000) * 100))
            pid += 1
    return customers, orders, payments


@pytest.mark.parametrize("seed", [0, 1, 2, 3, 4])
def test_matches_old_random(seed):
    c, o, p = _random_data(seed)
    new = _run(NEW_SQL, c, o, p).sort_values("customer_id").reset_index(drop=True)
    old = _run(OLD_SQL, c, o, p).sort_values("customer_id").reset_index(drop=True)
    assert list(new.columns) == list(old.columns)
    pdt.assert_frame_equal(new, old, check_dtype=False)
