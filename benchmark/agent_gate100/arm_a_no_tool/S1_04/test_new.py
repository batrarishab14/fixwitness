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


def _run(sql, orders, items):
    con = duckdb.connect()
    con.execute(SCHEMA)
    if orders:
        con.executemany("insert into raw_orders values (?, ?, ?, ?, ?, ?, ?)", orders)
    if items:
        con.executemany("insert into order_items_enriched values (?, ?, ?, ?, ?, ?)", items)
    return con.execute(sql).df()


ORDERS = [
    ("o1", "s1", "c1", 500, 40, 540, "2024-01-01 10:00:00"),
    ("o2", "s1", "c1", 900, 70, 970, "2024-01-02 12:30:00"),
    ("o3", "s2", "c2", 300, 20, 320, "2024-01-01 09:00:00"),
    ("o4", "s2", "c2", 100, 10, 110, "2024-01-03 09:00:00"),  # no items
]
ITEMS = [
    ("oi1", "o1", 1.0, 3.0, 1, 0),
    ("oi2", "o1", 0.5, 2.0, 0, 1),
    ("oi3", "o2", 2.0, 5.0, 1, 0),
    ("oi4", "o3", 0.25, 1.0, 0, 1),
]


def test_single_statement_and_no_compute_booleans():
    assert len(duckdb.extract_statements(NEW_SQL)) == 1
    assert "compute_booleans" not in NEW_SQL
    assert "customer_order_count" not in NEW_SQL


def test_explicit_values():
    out = _run(NEW_SQL, ORDERS, ITEMS).set_index("order_id")
    assert out.loc["o1", "order_cost"] == pytest.approx(1.5)
    assert out.loc["o1", "order_items_subtotal"] == pytest.approx(5.0)
    assert out.loc["o1", "count_food_items"] == 1
    assert out.loc["o1", "count_drink_items"] == 1
    assert out.loc["o1", "count_order_items"] == 2
    assert bool(out.loc["o1", "is_food_order"]) and bool(out.loc["o1", "is_drink_order"])
    assert out.loc["o1", "customer_order_number"] == 1
    assert out.loc["o2", "customer_order_number"] == 2
    assert out.loc["o2", "is_drink_order"] == False  # noqa: E712
    assert pd.isna(out.loc["o4", "is_food_order"])
    assert out.loc["o4", "customer_order_number"] == 2


def test_matches_old_fixed_data_and_columns():
    new = _run(NEW_SQL, ORDERS, ITEMS).sort_values("order_id").reset_index(drop=True)
    old = _run(OLD_SQL, ORDERS, ITEMS).sort_values("order_id").reset_index(drop=True)
    assert list(new.columns) == list(old.columns)
    pdt.assert_frame_equal(new, old, check_dtype=False)


@pytest.mark.parametrize("seed", [0, 1, 2, 3])
def test_matches_old_random(seed):
    rnd = random.Random(seed)
    orders = []
    for i in range(1, 25):
        hour = i  # unique timestamp per order keeps row_number deterministic
        orders.append((f"o{i}", "s1", f"c{rnd.randint(1, 5)}", 100, 10, 110,
                       f"2024-01-{1 + hour // 24:02d} {hour % 24:02d}:00:00"))
    items = []
    k = 1
    for o in orders:
        for _ in range(rnd.randint(0, 3)):
            items.append((f"oi{k}", o[0], rnd.random(), rnd.random() * 10,
                          rnd.randint(0, 1), rnd.randint(0, 1)))
            k += 1
    new = _run(NEW_SQL, orders, items).sort_values("order_id").reset_index(drop=True)
    old = _run(OLD_SQL, orders, items).sort_values("order_id").reset_index(drop=True)
    assert list(new.columns) == list(old.columns)
    pdt.assert_frame_equal(new, old, check_dtype=False)
