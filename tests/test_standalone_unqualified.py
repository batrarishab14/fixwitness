"""Unqualified columns in the standalone inference: resolved only when exactly one source can own the name."""
import importlib.util
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
HAVE = importlib.util.find_spec("sqlglot") is not None


def infer(sql, dialect=None):
    from fixwitness.standalone import infer_sql_schema
    return infer_sql_schema(sql, dialect=dialect)[0]


def refuses(test, sql, dialect=None):
    from fixwitness.standalone import InferenceError, infer_sql_schema
    with test.assertRaises(InferenceError) as cm:
        infer_sql_schema(sql, dialect=dialect)
    return str(cm.exception)


@unittest.skipUnless(HAVE, "needs sqlglot")
class UnqualifiedColumns(unittest.TestCase):
    def test_cte_with_known_projection_lacking_the_name_is_excluded(self):
        s = infer("WITH c AS (SELECT id FROM a) SELECT amount FROM b JOIN c ON b.id = c.id")
        self.assertIn("amount", s["b"])
        self.assertNotIn("amount", s["a"])

    def test_derived_table_with_known_projection_is_excluded(self):
        s = infer("SELECT amount FROM b, (SELECT id FROM a) AS d WHERE d.id = b.id")
        self.assertIn("amount", s["b"])

    def test_source_that_provably_shows_the_name_owns_it(self):
        s = infer("WITH c AS (SELECT id, first_day FROM a) SELECT first_day FROM b JOIN c ON b.id = c.id")
        self.assertIn("first_day", s["a"])
        self.assertNotIn("first_day", s["b"])

    def test_cte_defined_but_not_read_is_not_a_source(self):
        s = infer("WITH unused AS (SELECT 1 AS x FROM z), c AS (SELECT amount FROM a) SELECT amount FROM c")
        self.assertIn("amount", s["a"])

    def test_unnest_with_alias_exposes_only_the_alias(self):
        s = infer("SELECT country, tag FROM t, UNNEST(tags) AS tag WHERE country = 'US'", dialect="bigquery")
        self.assertIn("country", s["t"])
        self.assertIn("tags", s["t"])
        self.assertNotIn("tag", s["t"])

    def test_unnest_alias_name_resolves_to_the_unnest(self):
        s = infer("SELECT x FROM t, UNNEST(arr) AS x", dialect="bigquery")
        self.assertNotIn("x", s["t"])

    def test_using_column_exists_on_both_sides(self):
        s = infer("WITH c AS (SELECT gclid, d FROM a) SELECT gclid FROM b JOIN c USING (gclid)")
        self.assertIn("gclid", s["a"])
        self.assertIn("gclid", s["b"])

    def test_function_parameter_is_not_a_column(self):
        s = infer("CREATE FUNCTION f(p INT64) AS ((WITH c AS (SELECT x FROM t) SELECT x + p FROM c))", dialect="bigquery")
        self.assertEqual(set(s["t"]), {"x"})

    # ---- must still refuse -------------------------------------------------
    def test_two_physical_tables_stay_ambiguous(self):
        self.assertIn("more than one table", refuses(self, "SELECT amount FROM a JOIN b ON a.id = b.id"))

    def test_select_star_cte_stays_ambiguous(self):
        self.assertIn("more than one table", refuses(self, "WITH c AS (SELECT * FROM a) SELECT amount FROM b, c"))

    def test_star_with_except_stays_ambiguous(self):
        refuses(self, "WITH c AS (SELECT * EXCEPT (id) FROM a) SELECT amount FROM b, c", dialect="bigquery")

    def test_set_operation_source_stays_ambiguous(self):
        refuses(self, "WITH c AS (SELECT id FROM a UNION ALL SELECT * FROM z) SELECT amount FROM b, c")

    def test_set_operation_with_known_branches_excludes_the_name(self):
        s = infer("WITH c AS (SELECT id FROM a UNION ALL SELECT id FROM z) SELECT amount FROM b, c")
        self.assertIn("amount", s["b"])
        self.assertNotIn("amount", s["a"])

    def test_unnest_without_alias_stays_ambiguous(self):
        refuses(self, "SELECT country FROM t, UNNEST(items)", dialect="bigquery")

    def test_parameter_shadowed_by_a_physical_table_is_not_decided(self):
        refuses(self, "CREATE FUNCTION f(p INT64) AS ((SELECT p FROM a, b))", dialect="bigquery")

    def test_name_nobody_shows_and_no_parameter_refuses(self):
        self.assertIn("no table in scope", refuses(self, "WITH c AS (SELECT id FROM a), d AS (SELECT id FROM b) SELECT zz FROM c, d"))

    def test_natural_join_is_not_decided(self):
        refuses(self, "WITH c AS (SELECT id FROM a) SELECT id2 FROM b NATURAL JOIN c")

    def test_using_over_three_sources_is_not_decided(self):
        refuses(self, "SELECT k FROM a JOIN b USING (k) JOIN c USING (k)")


if __name__ == "__main__":
    unittest.main()
