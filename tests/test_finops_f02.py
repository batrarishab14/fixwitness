"""Tests for WARN_FINOPS gap F02 (LEFT JOIN fan-out hidden by COUNT(DISTINCT)).

Inputs written by Gemini (untested), adapted to the real finops_warnings API by Claude.
"""
import importlib.util
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
HAVE = all(importlib.util.find_spec(m) for m in ("duckdb", "sqlglot"))

ORD_SHIP = {
    "orders": {"id": "integer", "amount": "number"},
    "shipments": {"shipment_id": "integer", "order_id": "integer"},
}


@unittest.skipUnless(HAVE, "needs duckdb and sqlglot")
class FinOpsF02LeftJoinFanoutTests(unittest.TestCase):
    def _run(self, old_sql, new_sql, schema, tables):
        from fixwitness.finops import finops_warnings
        from fixwitness.sqlequiv import Input

        return finops_warnings(old_sql, new_sql, schema, None, None, [Input("t", tables)])

    def test_left_join_fanout_hidden_by_count_distinct_flagged(self):
        w = self._run(
            "SELECT o.id, COUNT(o.amount) AS n FROM orders o GROUP BY o.id",
            "SELECT o.id, COUNT(DISTINCT o.amount) AS n FROM orders o "
            "LEFT JOIN shipments s ON o.id = s.order_id GROUP BY o.id",
            ORD_SHIP,
            {
                "orders": [{"id": 1, "amount": "10.0"}, {"id": 2, "amount": "20.0"}],
                "shipments": [
                    {"shipment_id": 101, "order_id": 1},
                    {"shipment_id": 102, "order_id": 1},
                    {"shipment_id": 103, "order_id": 1},
                    {"shipment_id": 104, "order_id": 2},
                ],
            },
        )
        self.assertIn("FAN_OUT", [x["code"] for x in w])

    def test_left_join_with_unique_right_key_not_flagged(self):
        w = self._run(
            "SELECT o.id, COUNT(o.amount) AS n FROM orders o GROUP BY o.id",
            "SELECT o.id, COUNT(DISTINCT o.amount) AS n FROM orders o "
            "LEFT JOIN customers c ON o.customer_id = c.id GROUP BY o.id",
            {
                "orders": {"id": "integer", "customer_id": "integer", "amount": "number"},
                "customers": {"id": "integer", "tier": "text"},
            },
            {
                "orders": [
                    {"id": 1, "customer_id": 10, "amount": "10.0"},
                    {"id": 2, "customer_id": 10, "amount": "20.0"},
                    {"id": 3, "customer_id": 20, "amount": "30.0"},
                ],
                "customers": [{"id": 10, "tier": "gold"}, {"id": 20, "tier": "silver"}],
            },
        )
        self.assertEqual(w, [])

    def test_inner_join_fanout_unchanged(self):
        w = self._run(
            "SELECT o.id, o.amount FROM orders o",
            "SELECT o.id, o.amount FROM orders o INNER JOIN shipments s ON o.id = s.order_id",
            ORD_SHIP,
            {
                "orders": [{"id": 1, "amount": "10.0"}, {"id": 2, "amount": "20.0"}],
                "shipments": [{"shipment_id": i, "order_id": 1 if i <= 3 else 2} for i in range(1, 7)],
            },
        )
        fan = [x for x in w if x["code"] == "FAN_OUT"]
        self.assertEqual(len(fan), 1)
        self.assertEqual(fan[0]["old_measure"], 0.0)
        self.assertEqual(fan[0]["new_measure"], 3.0)

    def test_one_row_scalar_cross_join_stays_unflagged(self):
        w = self._run(
            "SELECT o.id FROM orders o WHERE o.order_date = (SELECT MAX(order_date) FROM orders)",
            "SELECT o.id FROM orders o, (SELECT MAX(order_date) AS d FROM orders) m WHERE o.order_date = m.d",
            {"orders": {"id": "integer", "order_date": "date"}},
            {
                "orders": [
                    {"id": 1, "order_date": "2024-01-01"},
                    {"id": 2, "order_date": "2024-01-02"},
                    {"id": 3, "order_date": "2024-01-02"},
                ]
            },
        )
        self.assertEqual(w, [])


if __name__ == "__main__":
    unittest.main()
