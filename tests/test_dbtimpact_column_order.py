"""Regression tests."""
import pytest

pytest.importorskip("sqlglot")

import unittest

from fixwitness import dbtimpact

SCHEMA = {"t": {"b": "integer", "a": "integer", "c": "integer"}}
OLD_STAR = "SELECT * FROM t"
NEW_ORDERED = "SELECT b, a, c FROM t"          # same columns, different order
NEW_DROPPED = "SELECT b, a FROM t"             # a real difference: column c is gone


class DbtReachColumnOrder(unittest.TestCase):
    def _cmp(self, old, new):
        # the same path dbt_impact takes: the schema builder orders columns (sorted), then the model is compared
        schema, src, notes = dbtimpact._build_model_schema(old, new, SCHEMA, {}, "duckdb")
        return dbtimpact._compare_model(old, new, schema, src, notes, "duckdb", 40, 7)

    def test_reordered_columns_are_same(self):
        r = self._cmp(OLD_STAR, NEW_ORDERED)
        self.assertEqual(r["status"], "SAME", r)

    def test_dropped_column_still_differs(self):
        r = self._cmp(OLD_STAR, NEW_DROPPED)
        self.assertEqual(r["status"], "DIFFERS", r)


if __name__ == "__main__":
    unittest.main()
