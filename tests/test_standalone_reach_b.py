"""Tests for Brief Q Part B: diff-scoped dialect gate."""
import importlib.util
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

HAVE = all(importlib.util.find_spec(m) for m in ("duckdb", "sqlglot"))


@unittest.skipUnless(HAVE, "needs duckdb and sqlglot")
class StandaloneReachB(unittest.TestCase):
    def test_b1_unchanged_upstream_unnest_and_window_order_waived(self):
        from fixwitness.standalone import verify_sql
        ddl = "CREATE TABLE t (id INTEGER, x INTEGER, items VARCHAR[]);"
        old = (
            "WITH base AS ("
            "  SELECT id, item, ROW_NUMBER() OVER (PARTITION BY id ORDER BY x) AS rn "
            "  FROM t, UNNEST(items) AS item"
            ") SELECT id, item FROM base WHERE rn = 1 AND id > 1"
        )
        new = (
            "WITH base AS ("
            "  SELECT id, item, ROW_NUMBER() OVER (PARTITION BY id ORDER BY x) AS rn "
            "  FROM t, UNNEST(items) AS item"
            ") SELECT id, item FROM base WHERE rn = 1 AND id >= 1"
        )
        rec = verify_sql(old, new, ddl, dialect="bigquery")
        self.assertEqual(rec["status"], "FAIL_DIVERGENCE", rec.get("detail"))
        self.assertIn("dialect_gate_waived", rec)
        self.assertTrue(any("Unnest:" in r for r in rec["dialect_gate_waived"]))
        self.assertTrue(any("ORDER BY in a window" in r for r in rec["dialect_gate_waived"]))
        self.assertEqual(rec.get("confidence"), "reduced")
        self.assertTrue(any(n.startswith("REDUCED CONFIDENCE: dialect gate waived") for n in rec["notes"]))
        self.assertIn("-- dialect gate waived:", rec["repro_sql"])

    def test_b1_same_construct_inside_changed_select_stays_unsure(self):
        from fixwitness.standalone import verify_sql
        ddl = "CREATE TABLE t (id INTEGER, items VARCHAR[]);"
        old = "SELECT id, item FROM t, UNNEST(items) AS item WHERE id > 1"
        new = "SELECT id, item FROM t, UNNEST(items) AS item WHERE id >= 1"
        rec = verify_sql(old, new, ddl, dialect="bigquery")
        self.assertEqual(rec["status"], "UNSURE")
        self.assertNotIn("dialect_gate_waived", rec)

    def test_b1_unchanged_construct_reading_changed_cte_stays_unsure(self):
        from fixwitness.standalone import verify_sql
        ddl = "CREATE TABLE t (id INTEGER, flag INTEGER, items VARCHAR[]);"
        old = "WITH c AS (SELECT id, items FROM t WHERE flag = 1) SELECT id, item FROM c, UNNEST(items) AS item"
        new = "WITH c AS (SELECT id, items FROM t WHERE flag = 2) SELECT id, item FROM c, UNNEST(items) AS item"
        rec = verify_sql(old, new, ddl, dialect="bigquery")
        self.assertEqual(rec["status"], "UNSURE")
        self.assertNotIn("dialect_gate_waived", rec)

    def test_b1_unmapped_sqlglot_construct_stays_unsure(self):
        from fixwitness.standalone import verify_sql
        ddl = "CREATE TABLE t (id INTEGER, x VARCHAR, items VARCHAR[]);"
        old = "WITH c AS (SELECT id, item FROM t, UNNEST(items) AS item) SELECT id FROM c WHERE x = 'a'"
        new = "WITH c AS (SELECT id, item FROM t, UNNEST(items) AS item) SELECT id FROM c WHERE x = 'b'"
        with patch("fixwitness.standalone._round_trips", return_value=False):
            rec = verify_sql(old, new, ddl, dialect="bigquery")
        self.assertEqual(rec["status"], "UNSURE")
        self.assertIn("sqlglot could not map every construct to DuckDB", rec["dialect_gate"])

    def test_b1_non_warehouse_dialect_postgres_stays_unsure(self):
        from fixwitness.standalone import verify_sql
        ddl = "CREATE TABLE t (id INTEGER, a INTEGER, b INTEGER);"
        old = "WITH c AS (SELECT id, a / b AS r FROM t) SELECT id FROM c WHERE id > 1"
        new = "WITH c AS (SELECT id, a / b AS r FROM t) SELECT id FROM c WHERE id >= 1"
        rec = verify_sql(old, new, ddl, dialect="postgres")
        self.assertEqual(rec["status"], "UNSURE")
        self.assertTrue(any("dialect postgres:" in r for r in rec["dialect_gate"]))

    def test_b1_multiset_duplicate_selects_one_changed_stays_unsure(self):
        from fixwitness.standalone import verify_sql
        ddl = "CREATE TABLE t (a INTEGER, b INTEGER);"
        old = "SELECT a / b AS r FROM t UNION ALL SELECT a / b AS r FROM t"
        new = "SELECT a / b AS r FROM t UNION ALL SELECT a + b AS r FROM t"
        rec = verify_sql(old, new, ddl, dialect="bigquery")
        self.assertEqual(rec["status"], "UNSURE")

    def test_b1_reordered_ctes_waives_identical_cte(self):
        from fixwitness.standalone import verify_sql
        ddl = "CREATE TABLE t (id INTEGER, a INTEGER, b INTEGER, x INTEGER);"
        old = (
            "WITH c1 AS (SELECT id, a / b AS r FROM t), "
            "c2 AS (SELECT id, x FROM t WHERE x > 1) "
            "SELECT c1.r, c2.x FROM c1 JOIN c2 ON c1.id = c2.id"
        )
        new = (
            "WITH c2 AS (SELECT id, x FROM t WHERE x >= 1), "
            "c1 AS (SELECT id, a / b AS r FROM t) "
            "SELECT c1.r, c2.x FROM c1 JOIN c2 ON c1.id = c2.id"
        )
        rec = verify_sql(old, new, ddl, dialect="bigquery")
        self.assertEqual(rec["status"], "FAIL_DIVERGENCE", rec.get("detail"))
        self.assertIn("dialect_gate_waived", rec)

    def test_b1_whitespace_and_comments_only_differences_waived(self):
        from fixwitness.standalone import verify_sql
        ddl = "CREATE TABLE t (id INTEGER, a INTEGER, b INTEGER);"
        old = "WITH c AS (SELECT /* old note */ id, a / b AS r FROM t) SELECT id FROM c WHERE id > 1"
        new = "WITH c AS (select   id, a / b as r -- new note\n from t) SELECT id FROM c WHERE id >= 1"
        rec = verify_sql(old, new, ddl, dialect="bigquery")
        self.assertEqual(rec["status"], "FAIL_DIVERGENCE", rec.get("detail"))
        self.assertIn("dialect_gate_waived", rec)

    def test_b1_mixed_waivable_and_non_waivable_stays_unsure_listing_both(self):
        from fixwitness.standalone import verify_sql
        ddl = "CREATE TABLE t (id INTEGER, s VARCHAR, items VARCHAR[]);"
        old = "WITH c AS (SELECT id, item FROM t, UNNEST(items) AS item) SELECT id, SUBSTR(s, 0, 2) FROM c"
        new = "WITH c AS (SELECT id, item FROM t, UNNEST(items) AS item) SELECT id, SUBSTR(s, 0, 3) FROM c"
        rec = verify_sql(old, new, ddl, dialect="bigquery")
        self.assertEqual(rec["status"], "UNSURE")
        self.assertTrue(any("Unnest:" in r for r in rec["dialect_gate"]))
        self.assertTrue(any("SUBSTR:" in r for r in rec["dialect_gate"]))
        self.assertTrue(any("Unnest:" in r for r in rec.get("dialect_gate_waived", [])))

    def test_b1_call_without_scope_returns_exact_existing_list(self):
        from fixwitness.standalone import dialect_gate
        ddl_schema = {"t": {"id": "integer", "items": "text"}}
        old = "WITH c AS (SELECT id, item FROM t, UNNEST(items) AS item) SELECT id FROM c WHERE id > 1"
        new = "WITH c AS (SELECT id, item FROM t, UNNEST(items) AS item) SELECT id FROM c WHERE id >= 1"
        without_scope = dialect_gate([old, new], "bigquery", ddl_schema)
        self.assertEqual(without_scope, ["Unnest: array/JSON semantics differ between engines"])


if __name__ == "__main__":
    unittest.main()
