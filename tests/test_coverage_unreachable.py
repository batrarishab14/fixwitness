"""Regression: the coverage report must flag a changed WHERE term that the other terms make unreachable.

Since #132 the generator builds rows for the literal in an added condition, so `id = 7777` is true on
some generated rows when tested alone. The term is still dead code in `a > 5 and a < 3 and id = 7777`.
The reached-rows probe (coverage._reached_probe) catches that. unittest-style so CI's unittest discover runs it.
"""
import unittest

import pytest

from fixwitness import sqlequiv

S = {"t": {"id": "integer", "a": "integer"}}


class UnreachableCondition(unittest.TestCase):
    @pytest.mark.needs("duckdb", "sqlglot")
    def test_term_made_unreachable_by_siblings_is_flagged(self):
        r = sqlequiv.check_equivalence("select id from t where a > 5 and a < 3",
                                       "select id from t where a > 5 and a < 3 and id = 7777", S)
        self.assertEqual(r["verdict"], "equivalent")
        self.assertTrue(any("never true" in g["reason"] for g in r["coverage"]["gaps"]), r["coverage"])

    @pytest.mark.needs("duckdb", "sqlglot")
    def test_reachable_redundant_term_is_not_flagged_unreachable(self):
        r = sqlequiv.check_equivalence("select id from t where a > 5",
                                       "select id from t where a > 5 and a > 4", S)
        self.assertEqual(r["verdict"], "equivalent")
        # reported as a gap ("filtered nothing"), and verify/check_edit (literal_gate) end UNSURE instead of PASS for it
        self.assertFalse(any("never true" in g["reason"] for g in r["coverage"]["gaps"]), r["coverage"])
        self.assertTrue(all("filtered nothing" in g["reason"] for g in r["coverage"]["gaps"]), r["coverage"])

    @pytest.mark.needs("sqlglot")
    def test_verdict_unchanged_by_the_extra_probe(self):
        r = sqlequiv.check_equivalence("select id from t where a > 5 and a < 3",
                                       "select id from t where a > 5 and a < 3 and id = 7777", S)
        self.assertNotIn("counterexample", r)


if __name__ == "__main__":
    unittest.main()
