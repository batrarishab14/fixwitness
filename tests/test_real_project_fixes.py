"""Fixes found by running fixwitness on real public dbt projects (jaffle-shop): foreign-key-aware
samples, seeds in nested folders, ISO timestamps read as timestamps, dangling-key inputs."""

import csv
import random
import tempfile
import unittest
from pathlib import Path

from fixwitness.discover import data_index
from fixwitness.fksample import find_edges, sample_tables
from fixwitness.sql import generate_sql_cases, table_types


def _write(path, header, rows):
    with path.open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(header)
        w.writerows(rows)


class RealProjectFixes(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)

    def test_sample_keeps_joining_rows(self):
        tmp = self.tmp
        rnd = random.Random(1)
        customers = [[f"c{i}", f"name{i}"] for i in range(900)]
        orders = [[f"o{i}", f"c{rnd.randrange(900)}", "2024-01-01T10:00:00"] for i in range(5000)]
        items = [[f"i{i}", f"o{rnd.randrange(5000)}"] for i in range(9000)]
        _write(tmp / "customers.csv", ["id", "name"], customers)
        _write(tmp / "orders.csv", ["id", "customer", "at"], orders)
        _write(tmp / "items.csv", ["id", "order_id"], items)
        paths = {n: tmp / f"{n}.csv" for n in ("customers", "orders", "items")}
        out, notes = sample_tables(paths, tmp / "cut")
        self.assertTrue(notes and "rows that still join" in notes[0])
        rows = {n: list(csv.reader(p.open()))[1:] for n, p in out.items()}
        self.assertLess(max(len(r) for r in rows.values()), 1500)
        order_ids = {r[0] for r in rows["orders"]}
        customer_ids = {r[0] for r in rows["customers"]}
        self.assertTrue(all(r[1] in order_ids for r in rows["items"]))
        self.assertTrue(all(r[1] in customer_ids for r in rows["orders"]))

    def test_small_tables_are_left_alone(self):
        _write(self.tmp / "a.csv", ["id"], [[i] for i in range(10)])
        out, notes = sample_tables({"a": self.tmp / "a.csv"}, self.tmp / "cut")
        self.assertEqual(out["a"], self.tmp / "a.csv")
        self.assertEqual(notes, [])

    def test_find_edges_by_value(self):
        tables = {"p": (["id"], [[str(i)] for i in range(20)]),
                  "c": (["p_id", "x"], [[str(i % 20), "a"] for i in range(50)])}
        self.assertEqual([(e.child, e.parent) for e in find_edges(tables)], [("c", "p")])

    def test_seeds_in_nested_folder_are_found(self):
        (self.tmp / "seeds" / "jaffle-data").mkdir(parents=True)
        (self.tmp / "seeds" / "jaffle-data" / "raw_orders.csv").write_text("id\n1\n")
        (self.tmp / "seeds" / "top.csv").write_text("id\n1\n")
        index = data_index([self.tmp])
        self.assertIn("raw_orders", index)
        self.assertIn("top", index)

    def test_iso_timestamps_are_timestamps(self):
        kinds = table_types(b"id,at,d\n1,2024-09-01T15:01:00,2024-09-01\n2,2024-09-02 10:00:00.5,2024-09-02\n")
        self.assertEqual((kinds["at"], kinds["d"], kinds["id"]), ("timestamp", "date", "integer"))

    def test_orphan_key_case_is_generated(self):
        orders = b"id,customer\n1,10\n2,20\n3,30\n"
        pays = b"id,order_id,amount\n1,1,5\n2,2,6\n3,3,7\n"
        types = {"orders": table_types(orders), "pays": table_types(pays)}
        cases = generate_sql_cases({"orders": orders, "pays": pays}, types, rows=3, max_cases=300)
        self.assertEqual([c.column for c in cases if c.category == "orphan-key"], ["pays.order_id"])


if __name__ == "__main__":
    unittest.main()
