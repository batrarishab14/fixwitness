"""Regression tests."""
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

from fixwitness import standalone

SCHEMA = "CREATE TABLE t (g INTEGER, v INTEGER, w INTEGER);"
# first v in sort order vs MIN(v): same answer when NULLs sort last, different when they sort first
OLD = "SELECT v FROM t ORDER BY v LIMIT 1"
NEW = "SELECT MIN(v) AS v FROM t HAVING COUNT(*) > 0"
# a pure rewrite: the same window, written without the subquery alias
OLD_EQ = "SELECT g, v, ROW_NUMBER() OVER (PARTITION BY g ORDER BY v DESC, w) AS rn FROM t"
NEW_EQ = "SELECT t.g AS g, t.v AS v, ROW_NUMBER() OVER (PARTITION BY t.g ORDER BY t.v DESC, t.w) AS rn FROM t"
REASON = "ORDER BY in a window or with LIMIT without NULLS FIRST/LAST: NULL ordering differs between engines"


def run(old, new, dialect=None, flag=True, **kw):
    return standalone.verify_sql(old, new, SCHEMA, dialect, max_cases=200, seed=1337, null_order_runs=flag, **kw)


@unittest.skipUnless(HAVE, "duckdb and sqlglot are needed")
class NullOrderRuns(unittest.TestCase):
    def test_flag_off_is_unchanged(self):
        default = standalone.verify_sql(OLD, NEW, SCHEMA, None, max_cases=200, seed=1337)
        off = run(OLD, NEW, flag=False)
        self.assertEqual(default, off)
        self.assertEqual(off["status"], "UNSURE")
        self.assertIn(REASON, off["dialect_gate"])
        self.assertNotIn("null_order_runs", off)

    def test_unknown_warehouse_fails_and_names_the_convention(self):
        rec = run(OLD, NEW)
        self.assertEqual(rec["status"], "FAIL_DIVERGENCE")
        runs = rec["null_order_runs"]
        self.assertGreaterEqual(len(runs), 2)
        failing = [r for r in runs if r["verdict"] == "different"]
        self.assertTrue(failing)
        self.assertTrue(all(r["convention"] == "nulls_are_small" for r in failing))
        self.assertTrue(any("NULL" in n and "first" in n for n in rec["notes"]))
        self.assertIn("repro_sql", rec)

    def test_named_warehouse_runs_only_its_own_convention(self):
        rec = run(OLD, NEW, dialect="duckdb")
        self.assertEqual([r["convention"] for r in rec["null_order_runs"]], ["nulls_are_last"])
        # no difference under this convention, and still not "same": one side has a LIMIT the other lacks
        self.assertEqual(rec["status"], "UNSURE")
        self.assertIn("LIMIT or OFFSET", rec["detail"])

    def test_equivalent_rewrite_passes_every_convention(self):
        rec = run(OLD_EQ, NEW_EQ)
        self.assertEqual(rec["status"], "PASS")
        convs = [r["convention"] for r in rec["null_order_runs"]]
        self.assertEqual(sorted(convs), ["nulls_are_large", "nulls_are_last", "nulls_are_small"])  # DESC key: 3 differ
        self.assertTrue(all(r["verdict"] == "equivalent" for r in rec["null_order_runs"]))

    def test_other_gate_reasons_still_stop_the_check(self):
        old = "SELECT v / 2 AS h FROM t ORDER BY v LIMIT 1"
        new = "SELECT MIN(v) / 2 AS h FROM t HAVING COUNT(*) > 0"
        rec = run(old, new)
        self.assertEqual(rec["status"], "UNSURE")
        self.assertNotIn("null_order_runs", rec)
        self.assertTrue(any(r.startswith("integer division") for r in rec["dialect_gate"]))

    def test_written_null_position_is_never_overwritten(self):
        self.assertIsNone(standalone._null_order_variants(OLD, "SELECT v FROM t ORDER BY v NULLS FIRST LIMIT 1", None))
        rec = run(OLD, "SELECT v FROM t ORDER BY v NULLS FIRST LIMIT 1")
        self.assertEqual(rec["status"], "UNSURE")
        self.assertNotIn("null_order_runs", rec)

    def test_rewrite_sets_every_order_key(self):
        variants = standalone._null_order_variants("SELECT ROW_NUMBER() OVER (ORDER BY a, b DESC) AS r FROM t",
                                                   "SELECT 1 AS r FROM t", None)
        by = {conv: old for conv, old, _ in variants}
        self.assertEqual(set(by), {"nulls_are_small", "nulls_are_large", "nulls_are_last"})
        for conv, want in (("nulls_are_small", (True, False)), ("nulls_are_large", (False, True)),
                           ("nulls_are_last", (False, False))):
            got = [o.args.get("nulls_first") for o in sqlglot.parse_one(by[conv]).find_all(sqlglot.exp.Ordered)]
            self.assertEqual(tuple(got), want, conv)


if __name__ == "__main__":
    unittest.main()
