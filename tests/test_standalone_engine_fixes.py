"""Standalone verify: CREATE/INSERT ... SELECT extraction, time-travel clauses, same-name tables under different paths,
and comment text in messages. Brief I (Gemini diff, ported by hand); statuses below are what main shows after the change."""
import importlib.util
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
HAVE = all(importlib.util.find_spec(m) for m in ("duckdb", "sqlglot"))

TT = "FOR SYSTEM_TIME AS OF TIMESTAMP '2020-01-01'"


def run(old, new, dialect=None):
    from fixwitness.standalone import verify_sql
    return verify_sql(old, new, dialect=dialect)


@unittest.skipUnless(HAVE, "needs duckdb and sqlglot")
class TimeTravel(unittest.TestCase):
    def test_same_clause_both_sides_is_ignored_and_the_change_is_found(self):
        rec = run(f"SELECT a FROM ds.t {TT} WHERE a>1", f"SELECT a FROM ds.t {TT} WHERE a>=1", "bigquery")
        self.assertEqual(rec["status"], "FAIL_DIVERGENCE")
        self.assertTrue(any("time-travel clause" in n and "ignored identically" in n for n in rec["notes"]))

    def test_same_clause_equivalent_pair_passes(self):
        rec = run(f"SELECT a FROM ds.t {TT} WHERE a>1", f"SELECT a FROM ds.t {TT} WHERE NOT a<=1", "bigquery")
        self.assertEqual(rec["status"], "PASS")

    def test_different_clause_is_unsure(self):
        rec = run(f"SELECT a FROM ds.t {TT} WHERE a>1",
                  "SELECT a FROM ds.t FOR SYSTEM_TIME AS OF TIMESTAMP '2021-01-01' WHERE a>1", "bigquery")
        self.assertEqual(rec["status"], "UNSURE")
        self.assertIn("time-travel clause differs", rec["detail"])

    def test_clause_on_one_side_only_is_unsure(self):
        rec = run(f"SELECT a FROM ds.t {TT} WHERE a>1", "SELECT a FROM ds.t WHERE a>1", "bigquery")
        self.assertEqual(rec["status"], "UNSURE")

    def test_one_table_read_now_and_in_the_past_is_unsure(self):
        sql = f"SELECT x.a FROM ds.t AS x JOIN ds.t AS y {TT} ON x.a = y.a"
        rec = run(sql, sql + " WHERE x.a > 1", "bigquery")
        self.assertEqual(rec["status"], "UNSURE")

    def test_query_without_clause_has_no_time_travel_note(self):
        rec = run("SELECT a FROM t WHERE a>1", "SELECT a FROM t WHERE a>=1")
        self.assertEqual(rec["status"], "FAIL_DIVERGENCE")
        self.assertFalse(any("time-travel" in n or "CREATE/INSERT" in n for n in rec["notes"]))


@unittest.skipUnless(HAVE, "needs duckdb and sqlglot")
class CreateInsertSelect(unittest.TestCase):
    def test_insert_select_changed_filter_fails(self):
        rec = run("INSERT INTO x SELECT a FROM t WHERE a>1", "INSERT INTO x SELECT a FROM t WHERE a>=1")
        self.assertEqual(rec["status"], "FAIL_DIVERGENCE")
        self.assertIn("compared the SELECT of the CREATE/INSERT; the target table and its column order were not compared", rec["notes"])

    def test_insert_select_equivalent_passes(self):
        rec = run("INSERT INTO x SELECT a FROM t WHERE a>1", "INSERT INTO x SELECT a FROM t WHERE NOT a<=1")
        self.assertEqual(rec["status"], "PASS")

    def test_insert_with_cte_keeps_the_cte(self):
        rec = run("WITH c AS (SELECT a FROM t) INSERT INTO x SELECT a FROM c WHERE a>1",
                  "WITH c AS (SELECT a FROM t) INSERT INTO x SELECT a FROM c WHERE a>=1")
        self.assertEqual(rec["status"], "FAIL_DIVERGENCE")

    def test_create_view_with_hyphenated_catalog(self):
        old = "CREATE OR REPLACE VIEW `moz-fx-data-shared-prod.ds.v` AS SELECT a FROM `moz-fx-data-shared-prod.ds.t`"
        rec = run(old, old + " WHERE a>1", "bigquery")
        self.assertEqual(rec["status"], "FAIL_DIVERGENCE")

    def test_create_vs_plain_select_is_compared_and_noted(self):
        rec = run("CREATE TABLE y AS SELECT a FROM t WHERE a>1", "SELECT a FROM t WHERE a>=1")
        self.assertEqual(rec["status"], "FAIL_DIVERGENCE")
        self.assertTrue(any("plain SELECT" in n for n in rec["notes"]))

    def test_different_target_names_are_noted_not_compared(self):
        rec = run("CREATE TABLE y AS SELECT a FROM t WHERE a>1", "CREATE TABLE z AS SELECT a FROM t WHERE NOT a<=1")
        self.assertEqual(rec["status"], "PASS")
        self.assertTrue(any("target names differ" in n for n in rec["notes"]))

    def test_create_with_values_stays_unsure(self):
        rec = run("CREATE TABLE x (a INT); INSERT INTO x VALUES (1)", "CREATE TABLE x (a INT); INSERT INTO x VALUES (2)")
        self.assertEqual(rec["status"], "UNSURE")
        self.assertIn("not a query", rec["detail"])

    def test_insert_values_stays_unsure(self):
        rec = run("INSERT INTO x VALUES (1)", "INSERT INTO x VALUES (2)")
        self.assertEqual(rec["status"], "UNSURE")

    def test_the_gate_still_reads_the_file_as_given(self):
        sql = "INSERT INTO x SELECT a, ROW_NUMBER() OVER (ORDER BY a) AS n FROM t"
        rec = run(sql, sql.replace("OVER (", "OVER (PARTITION BY a "), "bigquery")
        self.assertEqual(rec["status"], "UNSURE")
        self.assertIn("dialect gate", rec["detail"])


@unittest.skipUnless(HAVE, "needs duckdb and sqlglot")
class SameNameTables(unittest.TestCase):
    def test_two_projects_same_dataset_and_table_are_not_merged(self):
        rec = run("SELECT a FROM p1.ds.t UNION ALL SELECT a FROM p1.ds.t",
                  "SELECT a FROM p1.ds.t UNION ALL SELECT a FROM p2.ds.t")
        self.assertEqual(rec["status"], "FAIL_DIVERGENCE")

    def test_two_datasets_same_table_are_not_merged(self):
        rec = run("SELECT a FROM d1.t", "SELECT a FROM d2.t")
        self.assertEqual(rec["status"], "FAIL_DIVERGENCE")

    def test_bare_and_qualified_use_of_one_name_is_unsure(self):
        rec = run("SELECT a FROM t UNION ALL SELECT a FROM p1.ds.t", "SELECT a FROM p2.ds.t")
        self.assertEqual(rec["status"], "UNSURE")

    def test_one_path_only_is_unchanged(self):
        rec = run("SELECT a FROM ds.t WHERE a>1", "SELECT a FROM ds.t WHERE a>=1")
        self.assertEqual(rec["status"], "FAIL_DIVERGENCE")
        self.assertFalse(any("kept apart" in n for n in rec["notes"]))


@unittest.skipUnless(HAVE, "needs duckdb and sqlglot")
class CommentInMessage(unittest.TestCase):
    def test_message_has_no_comment_text(self):
        rec = run("SELECT s.x /* This should be gone */ FROM t", "SELECT s.x /* This should be gone */ FROM t WHERE 1=1")
        self.assertEqual(rec["status"], "NEEDS_SCHEMA")
        self.assertNotIn("/*", rec["detail"])
        self.assertNotIn("This should be gone", rec["detail"])
        self.assertIn("s.x", rec["detail"])


if __name__ == "__main__":
    unittest.main()
