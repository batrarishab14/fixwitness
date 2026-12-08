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

METHODS = ["credit_card", "coupon", "bank_transfer", "gift_card", "other"]


def _run(sql, orders, payments):
    con = duckdb.connect()
    con.execute(SCHEMA)
    if orders:
        con.executemany("insert into raw_orders values (?, ?, ?, ?)", orders)
    if payments:
        con.executemany("insert into raw_payments values (?, ?, ?, ?)", payments)
    return con.execute(sql).df()


def _random_data(seed, n_orders=30):
    rnd = random.Random(seed)
    orders = [(i, rnd.randint(1, 6), f"2024-01-{rnd.randint(1, 28):02d}", rnd.choice(["placed", "shipped"]))
              for i in range(1, n_orders + 1)]
    payments = []
    pid = 1
    for o in orders:
        if rnd.random() < 0.2:
            continue  # order with no payments
        for _ in range(rnd.randint(1, 4)):
            payments.append((pid, o[0], rnd.choice(METHODS), rnd.randint(0, 5000) * 100))
            pid += 1
    return orders, payments


def test_single_statement():
    assert len(duckdb.extract_statements(NEW_SQL)) == 1


def test_uses_filter_clause_and_no_case():
    lowered = NEW_SQL.lower()
    assert "filter (where" in lowered.replace("filter(where", "filter (where")
    assert "case when" not in lowered


def test_explicit_amounts_and_zero_for_missing_methods():
    orders = [(1, 10, "2024-01-01", "placed"), (2, 11, "2024-01-02", "placed")]
    payments = [
        (1, 1, "credit_card", 1000),
        (2, 1, "coupon", 500),
        (3, 2, "bank_transfer", 2000),
        (4, 2, "credit_card", 700),
        (5, 2, "other", 300),
    ]
    out = _run(NEW_SQL, orders, payments).set_index("order_id")
    assert out.loc[1, "credit_card_amount"] == 10.0
    assert out.loc[1, "coupon_amount"] == 5.0
    assert out.loc[1, "bank_transfer_amount"] == 0
    assert out.loc[1, "gift_card_amount"] == 0
    assert out.loc[1, "amount"] == 15.0
    assert out.loc[2, "credit_card_amount"] == 7.0
    assert out.loc[2, "bank_transfer_amount"] == 20.0
    assert out.loc[2, "amount"] == 30.0


def test_order_without_payments_matches_old_nulls():
    orders = [(1, 10, "2024-01-01", "placed")]
    new = _run(NEW_SQL, orders, [])
    old = _run(OLD_SQL, orders, [])
    assert len(new) == 1
    assert pd.isna(new.loc[0, "amount"])
    pdt.assert_frame_equal(new, old)


@pytest.mark.parametrize("seed", [0, 1, 2, 3])
def test_matches_old_on_random_data(seed):
    orders, payments = _random_data(seed)
    new = _run(NEW_SQL, orders, payments).sort_values("order_id").reset_index(drop=True)
    old = _run(OLD_SQL, orders, payments).sort_values("order_id").reset_index(drop=True)
    assert list(new.columns) == list(old.columns)
    pdt.assert_frame_equal(new, old, check_dtype=False)
