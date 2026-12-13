"""Named query parameters (@name) in standalone SQL: bound to a generated, varied value, never one fixed value."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

try:
    import duckdb  # noqa: F401
    import sqlglot  # noqa: F401
    HAVE = True
except ImportError:
    HAVE = False

if HAVE:
    from fixwitness.standalone import verify_sql


@unittest.skipUnless(HAVE, "needs sqlglot and duckdb")
class QueryParams(unittest.TestCase):
    def test_boundary_change_under_a_parameter_filter_is_caught(self):
        # a > 1 vs a >= 1 differs only where d equals the parameter: the generator must line the two up
        r = verify_sql("SELECT a FROM tbl WHERE d = @submission_date AND a > 1",
                       "SELECT a FROM tbl WHERE d = @submission_date AND a >= 1", dialect="bigquery")
        self.assertEqual(r["status"], "FAIL_DIVERGENCE", r)

    def test_identical_parameter_queries_pass(self):
        q = "SELECT a FROM tbl WHERE d = @submission_date AND a > 1"
        r = verify_sql(q, q + " ", dialect="bigquery")
        self.assertEqual(r["status"], "PASS", r)

    def test_parameter_type_follows_the_column(self):
        r = verify_sql("SELECT a FROM tbl WHERE n = @k", "SELECT a FROM tbl WHERE n = @k AND a > 0", dialect="bigquery")
        self.assertIn(r["status"], ("PASS", "FAIL_DIVERGENCE"), r)

    def test_note_names_the_parameter(self):
        r = verify_sql("SELECT a FROM tbl WHERE d = @p1", "SELECT a FROM tbl WHERE d = @p1 AND a > 0", dialect="bigquery")
        self.assertTrue(any("@p1" in n for n in r.get("notes", [])), r.get("notes"))

    def test_timestamp_function_types_the_column(self):
        r = verify_sql("SELECT TIMESTAMP(b) AS t FROM tbl WHERE a > 1", "SELECT TIMESTAMP(b) AS t FROM tbl WHERE a >= 1",
                       dialect="bigquery")
        self.assertNotIn("InvalidInput", str(r.get("counterexample", "")))
        self.assertIn(r["status"], ("FAIL_DIVERGENCE", "UNSURE"), r)

    def test_missing_optional_duckdb_module_is_unsure_not_a_divergence(self):
        from fixwitness import sqlequiv
        orig = sqlequiv._run
        def fake(sql, dialect, schema, tables, notes=None):
            return ("error", "InvalidInputException: Required module 'pytz' failed to import") if "a >=" in sql else ("ok", None)
        sqlequiv._run = fake
        try:
            rec = sqlequiv.check_equivalence("SELECT a FROM t WHERE a > 1", "SELECT a FROM t WHERE a >= 1", {"t": {"a": "integer"}},
                                             None, None, 10, 1, False, None, False, None)
        finally:
            sqlequiv._run = orig
        self.assertEqual(rec["verdict"], "error", rec)


if __name__ == "__main__":
    unittest.main()
