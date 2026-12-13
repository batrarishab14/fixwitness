"""Tests for Brief Q Part A: blocker reporting, safe Jinja config/if, and struct/derived/unqualified inference."""
import importlib.util
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

HAVE = all(importlib.util.find_spec(m) for m in ("duckdb", "sqlglot"))


@unittest.skipUnless(HAVE, "needs duckdb and sqlglot")
class StandaloneReachA(unittest.TestCase):
    def test_a1_blockers_collects_inference_and_gate_without_changing_fields(self):
        from fixwitness.standalone import verify_sql
        old = "SELECT client_info.client_id, a / b AS r FROM events"
        new = "SELECT client_info.client_id, b / a AS r FROM events"
        rec = verify_sql(old, new)
        self.assertEqual(rec["status"], "NEEDS_SCHEMA")
        self.assertEqual(rec["verdict"], "unverified")
        self.assertEqual(rec["schema_source"], "none")
        stages = [b["stage"] for b in rec["blockers"]]
        self.assertIn("inference", stages)
        self.assertIn("gate", stages)
        gate_reasons = [b["reason"] for b in rec["blockers"] if b["stage"] == "gate"]
        self.assertTrue(any("(schema unknown)" in r for r in gate_reasons), gate_reasons)

    def test_a1_blockers_empty_when_verdict_produced(self):
        from fixwitness.standalone import verify_sql
        rec = verify_sql("SELECT id FROM t WHERE x > 1", "SELECT id FROM t WHERE 1 < x")
        self.assertEqual(rec["status"], "PASS")
        self.assertEqual(rec["blockers"], [])

    def test_a1_full_record_equality_except_blockers_on_plain_query(self):
        from fixwitness.standalone import verify_sql
        rec = verify_sql("SELECT id, amount FROM orders WHERE status = 'paid'",
                         "SELECT id, amount FROM orders WHERE 'paid' = status")
        self.assertIn("blockers", rec)
        self.assertEqual(rec["blockers"], [])
        without_blockers = {k: v for k, v in rec.items() if k != "blockers"}
        self.assertEqual(without_blockers["status"], "PASS")
        self.assertEqual(without_blockers["verdict"], "equivalent")
        self.assertEqual(without_blockers["schema_source"], "inferred")
        self.assertEqual(without_blockers["warnings"], [])

    def test_a2_config_literal_renders_and_compares(self):
        from fixwitness.standalone import verify_sql
        old = "{{ config(materialized='table', tags=['daily'], full_refresh=False) }}\nSELECT id, amount FROM {{ ref('orders') }}"
        new = "{{- config(materialized='view') -}}\nSELECT id, amount FROM {{ ref('orders') }}"
        rec = verify_sql(old, new)
        self.assertEqual(rec["status"], "PASS")
        self.assertEqual(rec["blockers"], [])

    def test_a2_safe_if_branch_selection_and_conflicting_var_defaults(self):
        from fixwitness.standalone import verify_sql
        old = "SELECT id FROM {{ ref('orders') }} {% if var('k', 'a') == 'a' %} WHERE amount > 10 {% else %} WHERE amount > 20 {% endif %}"
        new = "SELECT id FROM {{ ref('orders') }} WHERE amount > 10"
        self.assertEqual(verify_sql(old, new)["status"], "PASS")
        conflict_new = "SELECT id FROM {{ ref('orders') }} {% if var('k', 'b') == 'a' %} WHERE amount > 10 {% else %} WHERE amount > 20 {% endif %}"
        rec = verify_sql(old, conflict_new)
        self.assertEqual(rec["status"], "NEEDS_SCHEMA")
        self.assertIn("Jinja var k has different defaults in old and new", rec["detail"])

    def test_a2_unsafe_if_for_and_macro_stay_refused_with_existing_message(self):
        from fixwitness.standalone import verify_sql
        expected = "nothing was run: Jinja control flow or tag ({% ... %}) cannot be rendered without dbt context"
        pairs = [
            ("SELECT id FROM {{ ref('o') }} {% if is_incremental() %} WHERE id > 1 {% endif %}", "SELECT id FROM {{ ref('o') }}"),
            ("SELECT {% for c in ['a', 'b'] %} {{ c }}, {% endfor %} id FROM {{ ref('o') }}", "SELECT a, b, id FROM {{ ref('o') }}"),
            ("{% macro m(x) %} {{ x }} {% endmacro %}", "{% macro m(x) %} {{ x }} {% endmacro %}"),
        ]
        for old, new in pairs:
            with self.subTest(old=old):
                rec = verify_sql(old, new)
                self.assertEqual(rec["status"], "NEEDS_SCHEMA")
                self.assertEqual(rec["detail"], expected)

    def test_a2_ambiguous_source_tables_across_pair_refused(self):
        from fixwitness.standalone import verify_sql
        rec = verify_sql("SELECT id FROM {{ source('a', 't') }}", "SELECT id FROM {{ source('b', 't') }}")
        self.assertEqual(rec["status"], "NEEDS_SCHEMA")
        self.assertIn("ambiguous table name t from different sources", rec["detail"])

    def test_a3_struct_field_provable_vs_unprovable(self):
        from fixwitness.standalone import verify_sql
        ok = verify_sql("SELECT client_info.client_id FROM events WHERE client_info.client_id = 'abc'",
                        "SELECT client_info.client_id FROM events WHERE 'abc' = client_info.client_id")
        self.assertEqual(ok["status"], "PASS")
        self.assertEqual(ok["schema"]["events"]["client_info"], "nested:STRUCT(client_id VARCHAR)")
        bad = verify_sql("SELECT client_info.client_id FROM events", "SELECT client_info.client_id FROM events")
        self.assertEqual(bad["status"], "NEEDS_SCHEMA")
        self.assertIn("client_id", bad["detail"])

    def test_a3_derived_table_provable_vs_unprovable(self):
        from fixwitness.standalone import verify_sql
        ok_old = "WITH c AS (SELECT dept_id, COUNT(*) AS cnt, CAST(rate AS DOUBLE) AS r FROM emp GROUP BY dept_id, rate) SELECT dept_id, cnt, r FROM c WHERE cnt > 1 AND r > 0.5"
        ok_new = "WITH c AS (SELECT dept_id, COUNT(*) AS cnt, CAST(rate AS DOUBLE) AS r FROM emp GROUP BY dept_id, rate) SELECT dept_id, cnt, r FROM c WHERE 1 < cnt AND 0.5 < r"
        self.assertEqual(verify_sql(ok_old, ok_new)["status"], "PASS")
        bad_old = "WITH c AS (SELECT mystery_fn(x) AS y FROM emp) SELECT y FROM c"
        # same as main before this change (the engine rejects the unknown function): never a PASS
        self.assertEqual(verify_sql(bad_old, bad_old)["status"], "UNSURE")

    def test_a3_unqualified_column_single_owner_vs_two_owners(self):
        from fixwitness.standalone import verify_sql
        ok = verify_sql("WITH c AS (SELECT id FROM a) SELECT amount FROM b JOIN c ON b.id = c.id WHERE amount > 10",
                        "WITH c AS (SELECT id FROM a) SELECT b.amount FROM b JOIN c ON b.id = c.id WHERE b.amount > 10")
        self.assertEqual(ok["status"], "PASS")
        amb = verify_sql("SELECT amount FROM a JOIN b ON a.id = b.id", "SELECT a.amount FROM a JOIN b ON a.id = b.id")
        self.assertEqual(amb["status"], "NEEDS_SCHEMA")
        self.assertIn("more than one table is in scope", amb["detail"])


if __name__ == "__main__":
    unittest.main()
