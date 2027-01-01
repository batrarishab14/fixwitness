import unittest

import pytest

from fixwitness import scriptunwrap
from fixwitness.standalone import verify_sql


class UnwrapTests(unittest.TestCase):
    @pytest.mark.needs("sqlglot")
    def test_drop_then_ctas_gives_the_select(self):
        sql, note = scriptunwrap.unwrap("DROP TABLE IF EXISTS t; CREATE TABLE t AS SELECT a FROM x;", "postgres")
        self.assertEqual(sql.upper().replace("\n", " ").strip(), "CREATE TABLE T AS SELECT A FROM X")
        self.assertTrue(note)

    @pytest.mark.needs("sqlglot")
    def test_view_and_or_replace(self):
        sql, note = scriptunwrap.unwrap("DROP VIEW IF EXISTS v; CREATE OR REPLACE VIEW v AS SELECT a FROM x", None)
        self.assertTrue(note)

    def test_other_statements_leave_the_file_alone(self):
        for s in ("INSERT INTO t SELECT a FROM x", "CREATE TABLE t (a int)", "SELECT 1; SELECT 2",
                  "CREATE TABLE t AS SELECT a FROM x; GRANT SELECT ON t TO u"):
            self.assertEqual(scriptunwrap.unwrap(s, "postgres"), (s, None), s)

    def test_plain_select_unchanged(self):
        self.assertEqual(scriptunwrap.unwrap("SELECT a FROM x", None), ("SELECT a FROM x", None))

    @pytest.mark.needs("duckdb", "sqlglot")
    def test_verify_compares_the_select_inside_a_script(self):
        schema = "CREATE TABLE x (a INTEGER, b INTEGER);"
        old = "DROP TABLE IF EXISTS t; CREATE TABLE t AS SELECT a, b FROM x WHERE a >= 0;"
        new = "DROP TABLE IF EXISTS t; CREATE TABLE t AS SELECT a, b FROM x WHERE a > 0;"
        self.assertEqual(verify_sql(old, new, schema)["status"], "FAIL_DIVERGENCE")
        self.assertEqual(verify_sql(old, old, schema)["status"], "PASS")


if __name__ == "__main__":
    unittest.main()


class VacuousPassTests(unittest.TestCase):
    def test_most_inputs_failing_on_both_sides_is_unsure(self):
        from fixwitness.standalone import _downgrade_vacuous_pass
        rec = {"status": "PASS", "verdict": "equivalent", "inputs_run": 335, "inputs_both_failed": 283}
        _downgrade_vacuous_pass(rec)
        self.assertEqual(rec["status"], "UNSURE")
        self.assertIn("283 of 335", rec["detail"])

    def test_few_failures_and_proofs_keep_pass(self):
        from fixwitness.standalone import _downgrade_vacuous_pass
        for rec in ({"status": "PASS", "inputs_run": 335, "inputs_both_failed": 95},
                    {"status": "PASS", "inputs_run": 0, "inputs_both_failed": 0},
                    {"status": "FAIL_DIVERGENCE", "inputs_run": 10, "inputs_both_failed": 9}):
            before = rec["status"]
            _downgrade_vacuous_pass(rec)
            self.assertEqual(rec["status"], before)
