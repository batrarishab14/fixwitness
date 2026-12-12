"""Standalone SQL inference: join-ON owner, CTE column lists, UNION projections, safe Jinja (ported from a Gemini draft)."""
import importlib.util
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
HAVE = importlib.util.find_spec("sqlglot") is not None and importlib.util.find_spec("duckdb") is not None


def verify(old_sql, new_sql, dialect=None):
    from fixwitness.standalone import verify_sql
    return verify_sql(old_sql, new_sql, dialect=dialect, max_cases=30, prove=False)


@unittest.skipUnless(HAVE, "needs sqlglot and duckdb")
class StandaloneInferenceV2(unittest.TestCase):
    def test_join_on_owner_pass(self):
        r = verify("SELECT a.x, b.amount FROM a JOIN b ON a.id = bid", "SELECT a.x, b.amount FROM a JOIN b ON a.id = b.bid")
        self.assertEqual(r["status"], "PASS")

    def test_join_on_owner_catches_divergence(self):
        r = verify("SELECT a.x FROM a LEFT JOIN b ON a.id = bid", "SELECT UPPER(a.x) AS x FROM a LEFT JOIN b ON a.id = b.bid")
        self.assertEqual(r["status"], "FAIL_DIVERGENCE")

    def test_union_cte_projection_pass(self):
        u = "WITH u AS (SELECT id, app_name FROM a UNION ALL SELECT id, app_name FROM b) "
        r = verify(u + "SELECT app_name FROM u JOIN c ON u.id = c.id", u + "SELECT u.app_name FROM u INNER JOIN c ON u.id = c.id")
        self.assertEqual(r["status"], "PASS")

    def test_cte_column_list_pass(self):
        r = verify("WITH c(cid, total) AS (SELECT id, amount FROM a) SELECT total FROM c JOIN b ON c.cid = b.id",
                   "WITH c(cid, total) AS (SELECT id, amount FROM a) SELECT c.total FROM c JOIN b ON c.cid = b.id")
        self.assertEqual(r["status"], "PASS")

    def test_safe_jinja_pass(self):
        r = verify("{# daily #} SELECT id, amount FROM {{ ref('orders') }} WHERE status = '{{ var(\"st\", \"paid\") }}'",
                   "SELECT id, amount FROM {{ source('raw', 'orders') }} WHERE status = '{{ var(\"st\", \"paid\") }}'")
        self.assertEqual(r["status"], "PASS")

    def test_safe_jinja_catches_divergence(self):
        r = verify("SELECT id, SUM(amount) AS total FROM {{ ref('orders') }} GROUP BY id",
                   "SELECT id, COUNT(amount) AS total FROM {{ ref('orders') }} GROUP BY id")
        self.assertEqual(r["status"], "FAIL_DIVERGENCE")

    # ---- must stay NEEDS_SCHEMA / UNSURE ----
    def test_ambiguous_unqualified_stays_needs_schema(self):
        r = verify("SELECT amount FROM a JOIN b ON a.id = b.bid", "SELECT amount FROM a INNER JOIN b ON a.id = b.bid")
        self.assertEqual(r["status"], "NEEDS_SCHEMA")

    def test_jinja_control_flow_stays_needs_schema(self):
        r = verify("SELECT id FROM {{ ref('orders') }} {% if is_incremental() %} WHERE id > 10 {% endif %}",
                   "SELECT id FROM {{ ref('orders') }}")
        self.assertEqual(r["status"], "NEEDS_SCHEMA")

    def test_jinja_var_without_default_stays_needs_schema(self):
        r = verify("SELECT id FROM {{ ref('orders') }} WHERE env = '{{ var(\"env\") }}'",
                   "SELECT id FROM {{ ref('orders') }} WHERE env = 'prod'")
        self.assertEqual(r["status"], "NEEDS_SCHEMA")

    def test_jinja_var_default_with_quote_is_refused(self):
        r = verify("SELECT id FROM {{ ref('o') }} WHERE e = '{{ var(\"x\", \"a' OR '1'='1\") }}'", "SELECT id FROM {{ ref('o') }}")
        self.assertEqual(r["status"], "NEEDS_SCHEMA")

    def test_jinja_arbitrary_expression_refused(self):
        r = verify("SELECT {{ __import__('os').system('x') }} FROM {{ ref('o') }}", "SELECT 1 FROM {{ ref('o') }}")
        self.assertEqual(r["status"], "NEEDS_SCHEMA")


if __name__ == "__main__":
    unittest.main()
