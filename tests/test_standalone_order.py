"""Tests for additive ORDER_DIVERGENCE verdict in standalone SQL verification."""
import importlib.util
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

HAVE = all(importlib.util.find_spec(m) for m in ("duckdb", "sqlglot"))

SCHEMA = """
CREATE TABLE orders (id INT, customer_id INT, amount DOUBLE, status TEXT, created DATE);
CREATE TABLE payments (order_id INT, amount DOUBLE);
"""


@unittest.skipUnless(HAVE, "needs duckdb and sqlglot")
class StandaloneOrderTests(unittest.TestCase):
    def test_direction_change_total_order_is_order_divergence(self):
        from fixwitness.standalone import verify_sql
        rec = verify_sql(
            "SELECT id, amount FROM orders ORDER BY id",
            "SELECT id, amount FROM orders ORDER BY id DESC",
            schema_text=SCHEMA,
        )
        self.assertEqual(rec["status"], "ORDER_DIVERGENCE")
        self.assertEqual(rec["verdict"], "equivalent")
        self.assertIn("order_divergence", rec)
        self.assertTrue(rec["order_divergence"]["tables"])

    def test_secondary_tiebreaker_flip_is_order_divergence(self):
        from fixwitness.standalone import verify_sql
        rec = verify_sql(
            "SELECT id, customer_id, amount FROM orders ORDER BY customer_id, id",
            "SELECT id, customer_id, amount FROM orders ORDER BY customer_id, id DESC",
            schema_text=SCHEMA,
        )
        self.assertEqual(rec["status"], "ORDER_DIVERGENCE")
        self.assertEqual(rec["verdict"], "equivalent")

    def test_positional_order_by_change_is_order_divergence(self):
        from fixwitness.standalone import verify_sql
        rec = verify_sql(
            "SELECT id, customer_id, amount FROM orders ORDER BY 1",
            "SELECT id, customer_id, amount FROM orders ORDER BY 2",
            schema_text=SCHEMA,
        )
        self.assertEqual(rec["status"], "ORDER_DIVERGENCE")

    def test_nulls_first_vs_last_is_order_divergence(self):
        from fixwitness.standalone import verify_sql
        rec = verify_sql(
            "SELECT id, amount FROM orders ORDER BY amount NULLS FIRST",
            "SELECT id, amount FROM orders ORDER BY amount NULLS LAST",
            schema_text=SCHEMA,
        )
        self.assertEqual(rec["status"], "ORDER_DIVERGENCE")

    def test_expression_over_output_column_is_order_divergence(self):
        from fixwitness.standalone import verify_sql
        rec = verify_sql(
            "SELECT id, amount FROM orders ORDER BY ABS(amount), id",
            "SELECT id, amount FROM orders ORDER BY amount, id",
            schema_text=SCHEMA,
        )
        self.assertEqual(rec["status"], "ORDER_DIVERGENCE")

    def test_grouped_alias_order_change_is_order_divergence(self):
        from fixwitness.standalone import verify_sql
        rec = verify_sql(
            "SELECT customer_id, SUM(amount) AS t FROM orders GROUP BY customer_id ORDER BY customer_id",
            "SELECT customer_id, SUM(amount) AS t FROM orders GROUP BY customer_id ORDER BY t DESC, customer_id",
            schema_text=SCHEMA,
        )
        self.assertEqual(rec["status"], "ORDER_DIVERGENCE")

    def test_ties_on_sort_key_not_claimed_as_order_divergence(self):
        from fixwitness.standalone import verify_sql
        rec = verify_sql(
            "SELECT id, status FROM orders ORDER BY status = 'paid'",
            "SELECT id, status FROM orders ORDER BY status = 'paid' DESC",
            schema_text=SCHEMA,
        )
        self.assertEqual(rec["status"], "PASS")
        self.assertEqual(rec["verdict"], "equivalent")
        self.assertNotIn("order_divergence", rec)

    def test_dropped_top_level_order_by_not_claimed(self):
        from fixwitness.standalone import verify_sql
        rec = verify_sql(
            "SELECT id, amount FROM orders ORDER BY id",
            "SELECT id, amount FROM orders",
            schema_text=SCHEMA,
        )
        self.assertEqual(rec["status"], "PASS")
        self.assertIn("order not defined by the query", rec.get("notes", []))

    def test_union_all_branch_swap_without_outer_order_not_claimed(self):
        from fixwitness.standalone import verify_sql
        rec = verify_sql(
            "SELECT id, amount FROM orders UNION ALL SELECT order_id, amount FROM payments",
            "SELECT order_id AS id, amount FROM payments UNION ALL SELECT id, amount FROM orders",
            schema_text=SCHEMA,
        )
        self.assertEqual(rec["status"], "PASS")
        self.assertNotIn("order_divergence", rec)

    def test_subquery_order_under_aggregate_is_pass(self):
        from fixwitness.standalone import verify_sql
        rec = verify_sql(
            "WITH s AS (SELECT amount FROM orders ORDER BY amount) SELECT SUM(amount) AS t FROM s",
            "WITH s AS (SELECT amount FROM orders ORDER BY amount DESC) SELECT SUM(amount) AS t FROM s",
            schema_text=SCHEMA,
        )
        self.assertEqual(rec["status"], "PASS")
        self.assertNotIn("order_divergence", rec)

    def test_identical_order_with_explicit_asc_is_pass(self):
        from fixwitness.standalone import verify_sql
        rec = verify_sql(
            "SELECT id, amount FROM orders ORDER BY id",
            "SELECT id, amount FROM orders ORDER BY id ASC",
            schema_text=SCHEMA,
        )
        self.assertEqual(rec["status"], "PASS")
        self.assertNotIn("order_divergence", rec)

    def test_value_divergence_wins_over_order_divergence(self):
        from fixwitness.standalone import verify_sql
        rec = verify_sql(
            "SELECT id, amount FROM orders WHERE amount > 0 ORDER BY id",
            "SELECT id, amount FROM orders WHERE amount >= 0 ORDER BY id DESC",
            schema_text=SCHEMA,
        )
        self.assertEqual(rec["status"], "FAIL_DIVERGENCE")
        self.assertEqual(rec["verdict"], "different")

    def test_ordered_flag_keeps_fail_divergence_behavior(self):
        from fixwitness.standalone import verify_sql
        rec = verify_sql(
            "SELECT id, amount FROM orders ORDER BY id",
            "SELECT id, amount FROM orders ORDER BY id DESC",
            schema_text=SCHEMA,
            ordered=True,
        )
        self.assertEqual(rec["status"], "FAIL_DIVERGENCE")
        self.assertEqual(rec["verdict"], "different")

    def test_repro_sql_replay_and_cli_exit_code(self):
        import duckdb
        from fixwitness import sqlequiv
        from fixwitness.standalone import verify_sql
        old = "SELECT id, amount FROM orders ORDER BY id"
        new = "SELECT id, amount FROM orders ORDER BY id DESC"
        rec = verify_sql(old, new, schema_text=SCHEMA)
        self.assertEqual(rec["status"], "ORDER_DIVERGENCE")
        ok, msg = sqlequiv.replay_proof(rec)
        self.assertTrue(ok, msg)
        self.assertIn("ORDER_DIVERGENCE", msg)
        con = duckdb.connect()
        con.execute(rec["repro_sql"])
        diff = con.execute(
            "SELECT * FROM (SELECT row_number() OVER () AS row_num, * FROM old_query) "
            "EXCEPT ALL SELECT * FROM (SELECT row_number() OVER () AS row_num, * FROM new_query)"
        ).fetchall()
        self.assertTrue(diff)
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "o.sql").write_text(old)
            (Path(d) / "n.sql").write_text(new)
            (Path(d) / "s.sql").write_text(SCHEMA)
            rc = subprocess.run(
                [sys.executable, "-m", "fixwitness", "verify", str(Path(d) / "o.sql"), str(Path(d) / "n.sql"), "--schema", str(Path(d) / "s.sql")],
                capture_output=True, text=True, env={"PYTHONPATH": str(ROOT / "src"), "PATH": "/usr/bin:/bin"},
            ).returncode
            self.assertEqual(rc, 1)


if __name__ == "__main__":
    unittest.main()
