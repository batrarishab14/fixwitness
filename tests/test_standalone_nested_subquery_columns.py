"""Regression tests."""
import importlib.util
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
HAVE = importlib.util.find_spec("sqlglot") is not None

OLD = ("SELECT claim_id, policy_id FROM (SELECT claim_id, policy_id, claim_status FROM claims) AS claims "
       "WHERE NOT EXISTS (SELECT 1 FROM (SELECT policy_id, reason FROM flagged_policies) AS flagged "
       "WHERE flagged.policy_id = claims.policy_id)")
NEW = ("SELECT claim_id, policy_id FROM (SELECT claim_id, policy_id, claim_status FROM claims) AS stg_claims "
       "WHERE NOT policy_id IN (SELECT policy_id FROM (SELECT policy_id, reason FROM flagged_policies) AS stg_flagged_policies)")


@unittest.skipUnless(HAVE, "needs sqlglot")
class NestedSubqueryColumns(unittest.TestCase):
    def test_exists_with_alias_named_like_the_source_table(self):
        from fixwitness.standalone import infer_sql_schema
        schema, _ = infer_sql_schema(OLD, dialect="bigquery")
        self.assertEqual(set(schema["flagged_policies"]), {"policy_id", "reason"})
        self.assertEqual(set(schema["claims"]), {"claim_id", "policy_id", "claim_status"})

    def test_in_subquery_over_a_derived_table(self):
        from fixwitness.standalone import infer_sql_schema
        schema, _ = infer_sql_schema(NEW, dialect="bigquery")
        self.assertEqual(set(schema["flagged_policies"]), {"policy_id", "reason"})

    def test_correlated_column_still_resolves_in_the_outer_scope(self):
        from fixwitness.standalone import infer_sql_schema
        schema, _ = infer_sql_schema(OLD, NEW, dialect="bigquery")
        self.assertEqual(schema["claims"]["policy_id"], schema["flagged_policies"]["policy_id"])

    @unittest.skipUnless(importlib.util.find_spec("duckdb") is not None, "needs duckdb")
    def test_not_exists_vs_not_in_is_a_difference(self):
        # NOT IN over a NULL key returns no rows; NOT EXISTS keeps the row
        from fixwitness.standalone import verify_sql
        rec = verify_sql(OLD, NEW, dialect="bigquery")
        self.assertNotIn("not found in derived table", str(rec))


if __name__ == "__main__":
    unittest.main()
