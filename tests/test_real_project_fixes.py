"""Fixes found by running fixwitness on real public dbt projects (jaffle-shop): foreign-key-aware
samples, seeds in nested folders, ISO timestamps read as timestamps."""

import csv
import random

from fixwitness.discover import data_index
from fixwitness.fksample import find_edges, sample_tables
from fixwitness.sql import table_types


def _write(path, header, rows):
    with path.open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(header)
        w.writerows(rows)


def test_sample_keeps_joining_rows(tmp_path):
    rnd = random.Random(1)
    customers = [[f"c{i}", f"name{i}"] for i in range(900)]
    orders = [[f"o{i}", f"c{rnd.randrange(900)}", "2024-01-01T10:00:00"] for i in range(5000)]
    items = [[f"i{i}", f"o{rnd.randrange(5000)}"] for i in range(9000)]
    _write(tmp_path / "customers.csv", ["id", "name"], customers)
    _write(tmp_path / "orders.csv", ["id", "customer", "at"], orders)
    _write(tmp_path / "items.csv", ["id", "order_id"], items)
    paths = {n: tmp_path / f"{n}.csv" for n in ("customers", "orders", "items")}
    out, notes = sample_tables(paths, tmp_path / "cut")
    assert notes and "rows that still join" in notes[0]
    rows = {n: list(csv.reader(p.open()))[1:] for n, p in out.items()}
    assert max(len(r) for r in rows.values()) < 1500
    order_ids = {r[0] for r in rows["orders"]}
    customer_ids = {r[0] for r in rows["customers"]}
    assert all(r[1] in order_ids for r in rows["items"])
    assert all(r[1] in customer_ids for r in rows["orders"])


def test_small_tables_are_left_alone(tmp_path):
    _write(tmp_path / "a.csv", ["id"], [[i] for i in range(10)])
    out, notes = sample_tables({"a": tmp_path / "a.csv"}, tmp_path / "cut")
    assert out["a"] == tmp_path / "a.csv" and notes == []


def test_find_edges_by_value():
    tables = {"p": (["id"], [[str(i)] for i in range(20)]),
              "c": (["p_id", "x"], [[str(i % 20), "a"] for i in range(50)])}
    assert [(e.child, e.parent) for e in find_edges(tables)] == [("c", "p")]


def test_seeds_in_nested_folder_are_found(tmp_path):
    (tmp_path / "seeds" / "jaffle-data").mkdir(parents=True)
    (tmp_path / "seeds" / "jaffle-data" / "raw_orders.csv").write_text("id\n1\n")
    (tmp_path / "seeds" / "top.csv").write_text("id\n1\n")
    index = data_index([tmp_path])
    assert "raw_orders" in index and "top" in index


def test_iso_timestamps_are_timestamps():
    kinds = table_types(b"id,at,d\n1,2024-09-01T15:01:00,2024-09-01\n2,2024-09-02 10:00:00.5,2024-09-02\n")
    assert kinds["at"] == "timestamp" and kinds["d"] == "date" and kinds["id"] == "integer"


def test_orphan_key_case_is_generated():
    from fixwitness.sql import generate_sql_cases
    orders = b"id,customer\n1,10\n2,20\n3,30\n"
    pays = b"id,order_id,amount\n1,1,5\n2,2,6\n3,3,7\n"
    types = {"orders": table_types(orders), "pays": table_types(pays)}
    cases = generate_sql_cases({"orders": orders, "pays": pays}, types, rows=3, max_cases=300)
    orphans = [c for c in cases if c.category == "orphan-key"]
    assert [c.column for c in orphans] == ["pays.order_id"]
