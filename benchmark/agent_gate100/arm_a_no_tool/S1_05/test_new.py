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


def _run(sql, items, orders, products, supplies):
    con = duckdb.connect()
    con.execute(SCHEMA)
    if items:
        con.executemany("insert into stg_order_items values (?, ?, ?)", items)
    if orders:
        con.executemany("insert into stg_orders values (?, ?)", orders)
    if products:
        con.executemany("insert into stg_products values (?, ?, ?, ?, ?)", products)
    if supplies:
        con.executemany("insert into stg_supplies values (?, ?, ?)", supplies)
    return con.execute(sql).df()


ITEMS = [
    ("oi1", "o1", "p1"),
    ("oi2", "o1", "p2"),
    ("oi3", "o2", "p1"),
    ("oi4", "o2", "p3"),  # product with no supplies
    ("oi5", "o3", None),  # null product
]
ORDERS = [("o1", "2024-01-01 10:00:00"), ("o2", "2024-01-02 10:00:00"), ("o3", "2024-01-03 10:00:00")]
PRODUCTS = [
    ("p1", "Latte", 4.0, 0, 1),
    ("p2", "Burger", 9.0, 1, 0),
    ("p3", "Water", 1.0, 0, 1),
]
SUPPLIES = [
    ("s1", "p1", 1.0),
    ("s2", "p1", 0.5),
    ("s3", "p2", 3.0),
]


def test_single_statement_and_no_summary_cte():
    assert len(duckdb.extract_statements(NEW_SQL)) == 1
    assert "order_supplies_summary" not in NEW_SQL


def test_explicit_supply_cost_is_summed_per_product():
    out = _run(NEW_SQL, ITEMS, ORDERS, PRODUCTS, SUPPLIES).set_index("order_item_id")
    assert out.loc["oi1", "supply_cost"] == pytest.approx(1.5)
    assert out.loc["oi2", "supply_cost"] == pytest.approx(3.0)
    assert out.loc["oi3", "supply_cost"] == pytest.approx(1.5)
    assert pd.isna(out.loc["oi4", "supply_cost"])
    assert pd.isna(out.loc["oi5", "supply_cost"])
    assert out.loc["oi1", "product_name"] == "Latte"
    assert out.loc["oi1", "ordered_at"] == pd.Timestamp("2024-01-01 10:00:00")


def test_one_row_per_order_item_and_matches_old_fixed():
    new = _run(NEW_SQL, ITEMS, ORDERS, PRODUCTS, SUPPLIES)
    old = _run(OLD_SQL, ITEMS, ORDERS, PRODUCTS, SUPPLIES)
    assert len(new) == len(ITEMS)
    assert list(new.columns) == list(old.columns)
    pdt.assert_frame_equal(
        new.sort_values("order_item_id").reset_index(drop=True),
        old.sort_values("order_item_id").reset_index(drop=True),
        check_dtype=False,
    )


@pytest.mark.parametrize("seed", [0, 1, 2, 3])
def test_matches_old_random(seed):
    rnd = random.Random(seed)
    products = [(f"p{i}", f"name{i}", rnd.random() * 10, rnd.randint(0, 1), rnd.randint(0, 1)) for i in range(1, 8)]
    supplies = [(f"s{i}", f"p{rnd.randint(1, 9)}", rnd.random() * 5) for i in range(1, 15)]
    orders = [(f"o{i}", f"2024-02-{rnd.randint(1, 28):02d} 08:00:00") for i in range(1, 12)]
    items = [(f"oi{i}", f"o{rnd.randint(1, 13)}", rnd.choice([None, f"p{rnd.randint(1, 9)}"]))
             for i in range(1, 30)]
    new = _run(NEW_SQL, items, orders, products, supplies)
    old = _run(OLD_SQL, items, orders, products, supplies)
    assert list(new.columns) == list(old.columns)
    pdt.assert_frame_equal(
        new.sort_values("order_item_id").reset_index(drop=True),
        old.sort_values("order_item_id").reset_index(drop=True),
        check_dtype=False,
    )
