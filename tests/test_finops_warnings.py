"""Tests for warning-only FinOps flags (CROSS_PRODUCT, FAN_OUT, DROPPED_PARTITION_FILTER)."""
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

HAVE = all(importlib.util.find_spec(m) for m in ("duckdb", "sqlglot"))

SCHEMA = """
CREATE TABLE sales (id INT, acct_id INT, qty INT, dt DATE, ts TIMESTAMP);
CREATE TABLE accounts (id INT, tier TEXT);
CREATE TABLE line_items (sale_id INT, sku TEXT);
"""


@unittest.skipUnless(HAVE, "needs duckdb and sqlglot")
class FinopsWarningsTests(unittest.TestCase):
    def test_cross_product_warns_when_join_condition_removed(self):
        from fixwitness.standalone import verify_sql
        rec = verify_sql(
            "SELECT s.id, a.tier FROM sales s JOIN accounts a ON a.id = s.acct_id",
            "SELECT s.id, a.tier FROM sales s CROSS JOIN accounts a",
            schema_text=SCHEMA,
        )
        codes = [w["code"] for w in rec["warnings"]]
        self.assertIn("CROSS_PRODUCT", codes)
        w = next(x for x in rec["warnings"] if x["code"] == "CROSS_PRODUCT")
        self.assertEqual(w["old_measure"], 0)
        self.assertGreater(w["new_measure"], 0)
        self.assertTrue(w["input_label"])

    def test_cross_product_silent_for_scalar_subquery_cross_join(self):
        from fixwitness.standalone import verify_sql
        rec = verify_sql(
            "SELECT id FROM sales WHERE qty = (SELECT MAX(qty) FROM sales)",
            "SELECT s.id FROM sales s CROSS JOIN (SELECT MAX(qty) AS mx FROM sales) m WHERE s.qty = m.mx",
            schema_text=SCHEMA,
        )
        self.assertEqual(rec["warnings"], [])

    def test_cross_product_silent_when_already_present_in_old(self):
        from fixwitness.standalone import verify_sql
        rec = verify_sql(
            "SELECT s.id, a.tier FROM sales s, accounts a",
            "SELECT s.id, a.tier FROM sales s CROSS JOIN accounts a",
            schema_text=SCHEMA,
        )
        self.assertEqual(rec["warnings"], [])

    def test_cross_product_silent_for_comma_join_with_where_equijoin(self):
        from fixwitness.standalone import verify_sql
        rec = verify_sql(
            "SELECT s.id, a.tier FROM sales s JOIN accounts a ON a.id = s.acct_id",
            "SELECT s.id, a.tier FROM sales s, accounts a WHERE a.id = s.acct_id",
            schema_text=SCHEMA,
        )
        self.assertEqual(rec["warnings"], [])

    def test_fan_out_warns_on_many_to_many_left_join(self):
        from fixwitness.finops import finops_warnings
        from fixwitness.sqlequiv import Input, parse_schema
        schema = parse_schema(SCHEMA)
        inp = Input(
            "custom_fanout",
            {
                "sales": [
                    {"id": 1, "acct_id": 10, "qty": 2, "dt": "2025-01-01", "ts": "2025-01-01 00:00:00"},
                    {"id": 2, "acct_id": 10, "qty": 3, "dt": "2025-01-01", "ts": "2025-01-01 00:00:00"},
                    {"id": 3, "acct_id": 10, "qty": 3, "dt": "2025-01-01", "ts": "2025-01-01 00:00:00"},
                ],
                # 3 sales x 4 accounts rows with the same key: join emits 12 rows = 3x its largest input (4)
                "accounts": [
                    {"id": 10, "tier": "gold"},
                    {"id": 10, "tier": "silver"},
                    {"id": 10, "tier": "bronze"},
                    {"id": 10, "tier": "basic"},
                ],
                "line_items": [],
            },
        )
        warnings = finops_warnings(
            "SELECT acct_id, SUM(qty) AS total FROM sales GROUP BY acct_id",
            "SELECT s.acct_id, SUM(s.qty) AS total FROM sales s LEFT JOIN accounts a ON a.id = s.acct_id GROUP BY s.acct_id",
            schema,
            inputs=[inp],
        )
        codes = [w["code"] for w in warnings]
        self.assertIn("FAN_OUT", codes)

    def test_fan_out_warns_when_masked_by_count_distinct(self):
        from fixwitness.standalone import verify_sql
        rec = verify_sql(
            "SELECT acct_id, COUNT(DISTINCT id) AS n FROM sales GROUP BY acct_id",
            "SELECT s.acct_id, COUNT(DISTINCT s.id) AS n FROM sales s JOIN line_items li ON li.sale_id = s.id GROUP BY s.acct_id",
            schema_text=SCHEMA,
        )
        codes = [w["code"] for w in rec["warnings"]]
        self.assertIn("FAN_OUT", codes)
        # (Claude fix: Gemini asserted PASS, but the inner join also drops sales without line items, so it is a real divergence;
        # the warning must not change that status)
        self.assertEqual(rec["status"], "FAIL_DIVERGENCE")

    def test_fan_out_silent_for_unique_dimension_left_join(self):
        from fixwitness.finops import finops_warnings
        from fixwitness.sqlequiv import Input, parse_schema
        schema = parse_schema(SCHEMA)
        inp = Input(
            "unique_dim",
            {
                "sales": [
                    {"id": 1, "acct_id": 10, "qty": 2, "dt": "2025-01-01", "ts": "2025-01-01 00:00:00"},
                    {"id": 2, "acct_id": 10, "qty": 3, "dt": "2025-01-01", "ts": "2025-01-01 00:00:00"},
                    {"id": 3, "acct_id": 20, "qty": 4, "dt": "2025-01-01", "ts": "2025-01-01 00:00:00"},
                ],
                "accounts": [
                    {"id": 10, "tier": "gold"},
                    {"id": 20, "tier": "silver"},
                ],
                "line_items": [],
            },
        )
        warnings = finops_warnings(
            "SELECT id, qty FROM sales",
            "SELECT s.id, s.qty, a.tier FROM sales s LEFT JOIN accounts a ON a.id = s.acct_id",
            schema,
            inputs=[inp],
        )
        self.assertEqual(warnings, [])

    def test_fan_out_silent_when_amplification_pre_existed(self):
        from fixwitness.standalone import verify_sql
        rec = verify_sql(
            "SELECT s.acct_id, SUM(s.qty) AS total FROM sales s JOIN line_items li ON li.sale_id = s.id GROUP BY s.acct_id",
            "SELECT s.acct_id, SUM(s.qty) AS total FROM sales AS s INNER JOIN line_items AS li ON li.sale_id = s.id GROUP BY 1",
            schema_text=SCHEMA,
        )
        self.assertEqual(rec["warnings"], [])

    def test_dropped_partition_filter_warns_with_proxy_wording(self):
        from fixwitness.standalone import verify_sql
        rec = verify_sql(
            "SELECT acct_id, SUM(qty) AS total FROM sales WHERE dt >= DATE '2025-01-01' GROUP BY acct_id",
            "SELECT acct_id, SUM(qty) AS total FROM sales GROUP BY acct_id",
            schema_text=SCHEMA,
        )
        codes = [w["code"] for w in rec["warnings"]]
        self.assertIn("DROPPED_PARTITION_FILTER", codes)
        w = next(x for x in rec["warnings"] if x["code"] == "DROPPED_PARTITION_FILTER")
        self.assertIn("proxy", w["message"].lower())
        self.assertIn("not a confirmed partition fact", w["message"].lower())
        self.assertGreater(w["new_measure"], w["old_measure"])

    def test_dropped_partition_filter_warns_when_timestamp_filter_widened(self):
        from fixwitness.standalone import verify_sql
        rec = verify_sql(
            "SELECT id FROM sales WHERE ts >= TIMESTAMP '2025-01-01 00:00:00'",
            "SELECT id FROM sales WHERE ts >= TIMESTAMP '2020-01-01 00:00:00'",
            schema_text=SCHEMA,
        )
        codes = [w["code"] for w in rec["warnings"]]
        self.assertIn("DROPPED_PARTITION_FILTER", codes)

    def test_dropped_partition_filter_silent_when_moved_into_cte(self):
        from fixwitness.standalone import verify_sql
        rec = verify_sql(
            "SELECT acct_id, SUM(qty) AS total FROM sales WHERE dt >= DATE '2025-01-01' GROUP BY acct_id",
            "WITH filtered AS (SELECT * FROM sales WHERE dt >= DATE '2025-01-01') SELECT acct_id, SUM(qty) AS total FROM filtered GROUP BY acct_id",
            schema_text=SCHEMA,
        )
        self.assertEqual(rec["warnings"], [])

    def test_dropped_partition_filter_silent_when_filter_tightened(self):
        from fixwitness.standalone import verify_sql
        rec = verify_sql(
            "SELECT id FROM sales WHERE dt >= DATE '2024-01-01'",
            "SELECT id FROM sales WHERE dt >= DATE '2025-01-01'",
            schema_text=SCHEMA,
        )
        self.assertEqual(rec["warnings"], [])

    def test_warnings_never_change_status_replay_or_cli_exit_code(self):
        from fixwitness import sqlequiv
        from fixwitness.standalone import verify_sql
        old = "SELECT s.id, a.tier FROM sales s JOIN accounts a ON a.id = s.acct_id"
        new = "SELECT s.id, a.tier FROM sales s CROSS JOIN accounts a"
        rec = verify_sql(old, new, schema_text=SCHEMA)
        self.assertEqual(rec["status"], "FAIL_DIVERGENCE")
        self.assertEqual(rec["verdict"], "different")
        self.assertTrue(any(w["code"] == "CROSS_PRODUCT" for w in rec["warnings"]))
        ok, _ = sqlequiv.replay_proof(rec)
        self.assertTrue(ok)

        old_pass = "SELECT acct_id, COUNT(DISTINCT id) AS n FROM sales GROUP BY acct_id"
        new_pass = "SELECT s.acct_id, COUNT(DISTINCT s.id) AS n FROM sales s JOIN line_items li ON li.sale_id = s.id GROUP BY s.acct_id"
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "o.sql").write_text(old_pass)
            (Path(d) / "n.sql").write_text(new_pass)
            (Path(d) / "s.sql").write_text(SCHEMA)
            proc = subprocess.run(
                [sys.executable, "-m", "fixwitness", "verify", str(Path(d) / "o.sql"), str(Path(d) / "n.sql"), "--schema", str(Path(d) / "s.sql")],
                capture_output=True, text=True, env={"PYTHONPATH": str(ROOT / "src"), "PATH": "/usr/bin:/bin"},
            )
            # Claude fix: this pair is a real divergence (inner join drops rows), so exit code 1 is the unchanged behaviour
            self.assertEqual(proc.returncode, 1)
            lines = proc.stdout.strip().splitlines()
            self.assertTrue(lines[0].startswith("fixwitness verify [FAIL_DIVERGENCE]:"))
            self.assertTrue(lines[1].startswith("WARN_FINOPS FAN_OUT:"))

    def test_unsure_and_missing_profile_keys_emit_no_warnings(self):
        from fixwitness.finops import finops_warnings
        from fixwitness.sqlequiv import parse_schema
        from fixwitness.standalone import verify_sql
        unsure = verify_sql("SELECT * FROM sales", "SELECT * FROM sales")
        self.assertEqual(unsure["status"], "NEEDS_SCHEMA")
        self.assertEqual(unsure["warnings"], [])

        notes: list[str] = []
        with patch("fixwitness.finops._profile_query", return_value={"unexpected_shape": True}):
            w = finops_warnings("SELECT id FROM sales", "SELECT id FROM sales", parse_schema(SCHEMA), notes=notes)
        self.assertEqual(w, [])
        self.assertTrue(any("finops profiling unavailable" in n for n in notes))


if __name__ == "__main__":
    unittest.main()
