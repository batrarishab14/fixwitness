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


def _run(sql, customers, orders):
    con = duckdb.connect()
    con.execute(SCHEMA)
    if customers:
        con.executemany("insert into raw_customers values (?, ?)", customers)
    if orders:
        con.executemany("insert into raw_orders values (?, ?, ?, ?, ?, ?, ?)", orders)
    return con.execute(sql).df()


CUSTOMERS = [("c1", "Ann"), ("c2", "Bob"), ("c3", "Cy")]
ORDERS = [
    ("o1", "s1", "c1", 1000, 80, 1080, "2024-01-01 10:00:00"),
    ("o2", "s1", "c1", 2000, 160, 2160, "2024-02-01 11:00:00"),
    ("o3", "s2", "c2", 500, 40, 540, "2024-03-01 09:00:00"),
]


def test_single_statement_and_no_repeated_count():
    assert len(duckdb.extract_statements(NEW_SQL)) == 1
    assert NEW_SQL.count("count(distinct") == 1


def test_explicit_values():
    out = _run(NEW_SQL, CUSTOMERS, ORDERS).set_index("customer_id")
    assert out.loc["c1", "count_lifetime_orders"] == 2
    assert out.loc["c1", "customer_type"] == "returning"
    assert out.loc["c1", "lifetime_spend"] == pytest.approx(32.40)
    assert out.loc["c1", "lifetime_spend_pretax"] == pytest.approx(30.0)
    assert out.loc["c1", "lifetime_tax_paid"] == pytest.approx(2.40)
    assert out.loc["c2", "count_lifetime_orders"] == 1
    assert out.loc["c2", "customer_type"] == "new"
    assert pd.isna(out.loc["c3", "count_lifetime_orders"])
    assert out.loc["c3", "customer_type"] == "new"


def test_matches_old_fixed_data():
    new = _run(NEW_SQL, CUSTOMERS, ORDERS).sort_values("customer_id").reset_index(drop=True)
    old = _run(OLD_SQL, CUSTOMERS, ORDERS).sort_values("customer_id").reset_index(drop=True)
    assert list(new.columns) == list(old.columns)
    pdt.assert_frame_equal(new, old, check_dtype=False)


@pytest.mark.parametrize("seed", [0, 1, 2, 3])
def test_matches_old_random(seed):
    rnd = random.Random(seed)
    customers = [(f"c{i}", f"name{i}") for i in range(1, 8)]
    orders = []
    for i in range(1, 30):
        subtotal = rnd.randint(0, 20000)
        tax = rnd.randint(0, 2000)
        orders.append((f"o{i}", f"s{rnd.randint(1, 3)}", f"c{rnd.randint(1, 9)}",
                       subtotal, tax, subtotal + tax, f"2024-0{rnd.randint(1, 9)}-1{rnd.randint(0, 9)} 12:00:00"))
    new = _run(NEW_SQL, customers, orders).sort_values("customer_id").reset_index(drop=True)
    old = _run(OLD_SQL, customers, orders).sort_values("customer_id").reset_index(drop=True)
    assert list(new.columns) == list(old.columns)
    pdt.assert_frame_equal(new, old, check_dtype=False)
