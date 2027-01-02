"""BigQuery edits without table definitions: what can be decided, and what must stay unanswered."""
import importlib.util
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
HAVE = importlib.util.find_spec("sqlglot") is not None and importlib.util.find_spec("duckdb") is not None


def status(old: str, new: str) -> dict:
    from fixwitness.standalone import verify_sql
    return verify_sql(old, new, dialect="bigquery")


@unittest.skipUnless(HAVE, "needs sqlglot and duckdb")
class UnqualifiedColumns(unittest.TestCase):
    Q = "SELECT o.id, name, total FROM orders o JOIN customers c ON o.customer_id = c.id WHERE total > 100"

    def test_a_difference_under_every_owner_is_reported(self):
        rec = status(self.Q, self.Q.replace("> 100", ">= 100"))
        self.assertEqual(rec["status"], "FAIL_DIVERGENCE", rec.get("detail"))
        self.assertTrue(any("every reading" in n for n in rec["notes"]))

    def test_no_difference_under_assumed_owners_is_not_reported_as_same(self):
        self.assertEqual(status(self.Q, self.Q.replace("total > 100", "100 < total"))["status"], "NEEDS_SCHEMA")

    def test_readings_that_disagree_stay_unanswered(self):
        # `flag = 1` can add a row only if `flag` belongs to the left table: on the right it is NULL where nothing matched
        old = "SELECT a.id FROM a LEFT JOIN b ON a.id = b.id WHERE b.id IS NOT NULL OR flag = 1"
        new = "SELECT a.id FROM a LEFT JOIN b ON a.id = b.id WHERE b.id IS NOT NULL"
        self.assertNotIn(status(old, new)["status"], ("PASS", "FAIL_DIVERGENCE"))


@unittest.skipUnless(HAVE, "needs sqlglot and duckdb")
class PassedThroughFields(unittest.TestCase):
    def test_a_field_only_carried_to_the_output_needs_no_type(self):
        old = "SELECT id, meta.city AS city FROM tbl WHERE id > 3"
        rec = status(old, old.replace("> 3", ">= 3"))
        self.assertEqual(rec["status"], "FAIL_DIVERGENCE", rec.get("detail"))

    def test_a_field_whose_value_is_read_stays_unanswered(self):
        for old in ("SELECT id FROM tbl WHERE id > 3 ORDER BY meta.city LIMIT 1",
                    "SELECT id, FORMAT('%t', meta.city) AS c FROM tbl WHERE id > 3",
                    "SELECT id, meta.city AS c FROM tbl WHERE id > 3 ORDER BY c LIMIT 1",
                    "SELECT meta.city, id FROM tbl WHERE id > 3 ORDER BY 1 LIMIT 1",
                    "SELECT id FROM (SELECT id, meta.city AS c FROM tbl) WHERE id > 3 AND FORMAT('%t', c) != 'z'"):
            with self.subTest(old):
                self.assertEqual(status(old, old.replace("> 3", ">= 3"))["status"], "NEEDS_SCHEMA")


@unittest.skipUnless(HAVE, "needs sqlglot and duckdb")
class SeveralFunctions(unittest.TestCase):
    OLD = ("CREATE FUNCTION d.bump(x INT64) AS (x + 1);\n"
           "CREATE FUNCTION d.clean(s STRING) AS (LOWER(TRIM(s)));  -- keep ; in comments")

    def test_the_changed_function_is_compared_and_named(self):
        rec = status(self.OLD, self.OLD.replace("x + 1", "x + 2"))
        self.assertEqual(rec["status"], "FAIL_DIVERGENCE", rec.get("detail"))
        self.assertTrue(rec["detail"].startswith("function d.bump:"), rec["detail"])

    def test_other_statements_keep_the_file_unanswered(self):
        rec = status(self.OLD + "\nSELECT 1;", self.OLD.replace("x + 1", "x + 2") + "\nSELECT 1;")
        self.assertNotEqual(rec["status"], "PASS")


if __name__ == "__main__":
    unittest.main()
