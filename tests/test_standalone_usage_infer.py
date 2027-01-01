"""--infer-from-usage: opt-in guesses for array-element / struct fields the SQL gives no type evidence for."""
import importlib.util
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
HAVE = importlib.util.find_spec("sqlglot") is not None and importlib.util.find_spec("duckdb") is not None

OLD = "SELECT id, meta.name FROM tbl WHERE id > 3"
NEW = "SELECT id, meta.name FROM tbl WHERE id >= 3"
UN_OLD = "SELECT t.id, e.key, e.value FROM tbl t, UNNEST(t.items) AS e WHERE e.key = 'a' AND t.id > 3"
UN_NEW = UN_OLD.replace("t.id > 3", "t.id >= 3")


@unittest.skipUnless(HAVE, "needs sqlglot and duckdb")
class UsageInfer(unittest.TestCase):
    def test_default_stays_strict(self):
        from fixwitness.standalone import verify_sql
        # the field's value is read (an ordering), so its type matters and is not guessed
        rec = verify_sql(OLD + " ORDER BY meta.name", NEW + " ORDER BY meta.name", dialect="bigquery")
        self.assertEqual(rec["status"], "NEEDS_SCHEMA")

    def test_flag_gives_a_verdict_and_says_types_were_guessed(self):
        from fixwitness.standalone import verify_sql
        rec = verify_sql(OLD, NEW, dialect="bigquery", usage_infer=True)
        self.assertEqual(rec["status"], "FAIL_DIVERGENCE")
        self.assertTrue(any("GUESSED" in n for n in rec["notes"]))

    def test_flag_equivalent_pair_passes(self):
        from fixwitness.standalone import verify_sql
        rec = verify_sql(OLD, OLD.replace("id > 3", "3 < id"), dialect="bigquery", usage_infer=True)
        self.assertEqual(rec["status"], "PASS")

    def test_unnest_element_fields_get_a_schema_but_the_dialect_gate_still_gives_no_verdict(self):
        from fixwitness.standalone import verify_sql
        # the element fields are only compared with text or carried to the output, so no flag is needed for a schema
        self.assertEqual(verify_sql(UN_OLD, UN_NEW, dialect="bigquery")["status"], "UNSURE")
        rec = verify_sql(UN_OLD, UN_NEW, dialect="bigquery", usage_infer=True)
        # arrays are translated now, but "no difference on generated inputs" over UNNEST is not reported as PASS
        self.assertEqual(rec["status"], "UNSURE")

    def test_unqualified_ambiguous_column_still_refused_with_flag(self):
        from fixwitness.standalone import verify_sql
        q = "SELECT a.id FROM a LEFT JOIN b ON a.id = b.id WHERE b.id IS NOT NULL"
        rec = verify_sql(q, q + " OR x = 1", dialect="bigquery", usage_infer=True)
        self.assertEqual(rec["status"], "NEEDS_SCHEMA")


if __name__ == "__main__":
    unittest.main()
