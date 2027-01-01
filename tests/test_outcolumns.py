"""Changed output columns are reported even when the queries cannot be run."""
import unittest

import pytest

from fixwitness.outcolumns import changed_columns, only_layout_changed, output_columns


class Names(unittest.TestCase):
    @pytest.mark.needs("sqlglot")
    def test_renamed_and_removed_columns(self):
        msg = changed_columns("SELECT a, b AS total FROM t", "SELECT a, b AS sum_b FROM t")
        self.assertIn("removed total", msg)
        self.assertIn("added sum_b", msg)
        self.assertIn("reordered", changed_columns("SELECT a, b FROM t", "SELECT b, a FROM t"))

    def test_nothing_is_said_when_the_text_does_not_fix_the_names(self):
        for sql in ("SELECT * FROM t", "SELECT t.* FROM t", "SELECT count(*) FROM t", "SELECT 1; SELECT 2", "{{ x }}"):
            self.assertIsNone(output_columns(sql), sql)

    def test_the_same_names_are_not_a_change(self):
        self.assertIsNone(changed_columns("SELECT A, b FROM t", "WITH c AS (SELECT 1 AS z) SELECT a, t.b FROM t"))


class Layout(unittest.TestCase):
    def test_spacing_and_comments_only(self):
        try:
            import sqlglot  # noqa: F401
        except ImportError:
            self.skipTest("needs sqlglot")
        self.assertTrue(only_layout_changed("FROM t |> PIVOT(SUM(a) FOR b IN ('x'))",
                                            "FROM t\n|> PIVOT (SUM(a) FOR b IN ('x'))  -- note"))
        self.assertFalse(only_layout_changed("SELECT 'a  b' FROM t", "SELECT 'a b' FROM t"))
        self.assertFalse(only_layout_changed("SELECT a AS x FROM t", "SELECT a AS X FROM t"))
        self.assertFalse(only_layout_changed("SELECT {{ a }} FROM t", "SELECT {{ a }}  FROM t"))
        self.assertFalse(only_layout_changed("SELECT now()", "SELECT now()"))
        self.assertFalse(only_layout_changed("SELECT a FROM t", "SELECT /*! STRAIGHT_JOIN */ a FROM t", "mysql"))


class Verdict(unittest.TestCase):
    def test_missing_definitions_still_report_changed_columns(self):
        try:
            import duckdb  # noqa: F401
            import sqlglot  # noqa: F401
        except ImportError:
            self.skipTest("needs duckdb and sqlglot")
        from fixwitness.standalone import verify_sql
        query = "SELECT h.value AS {} FROM t, UNNEST(response_headers) AS h WHERE h.name = 'x'"
        rec = verify_sql(query.format("one"), query.format("two"), dialect="bigquery")
        self.assertEqual(rec["status"], "FAIL_DIVERGENCE", rec)


if __name__ == "__main__":
    unittest.main()
