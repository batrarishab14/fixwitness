"""pandas -> Polars check on four real migration functions (benchmark/pandas_polars_outside, M01/M09/M10/M12).
Written by the same author as the code; the cases come from an outside repo, the expectations from our adjudication.
  M01, M10: real null-dependent differences -> still FAIL, and the counterexample says which column needs a null
  M09: the function expects a frame indexed by the key; inputs are built that way (no more Int64 crashes), the
       remaining difference is real and only with null keys (PASS with a caveat when the key is declared not_null)
  M12: the difference exists only for pandas' nullable Int64 -> UNSURE, not FAIL"""
import importlib.util
import json
import unittest
from pathlib import Path

from fixwitness.equiv.callargs import keyed_frame_params
from fixwitness.equiv.engine import summary_text, verify_change

try:
    import pandas  # noqa: F401
    import polars  # noqa: F401
except ImportError:
    pandas = None

CASES = Path(__file__).resolve().parent.parent / "benchmark" / "pandas_polars_outside" / "cases"


def _run(prefix, schema=None):
    d = next(CASES.glob(prefix + "_*"))
    fn = json.loads((d / "meta.json").read_text())["function"]
    return verify_change(f"{d}/after.py:{fn}", None, f"{d}/before.py:{fn}", schema, None, 3, False, None)


@unittest.skipIf(pandas is None, "pandas and polars not installed")
class PandasPolarsNullHints(unittest.TestCase):
    def test_m01_still_fails_and_names_the_null_column(self):
        r = _run("M01")
        self.assertEqual((r["verdict"], r["status"]), ("FAIL", "FAIL_DIVERGENCE"))
        self.assertTrue(r["counterexample"]["needs_null_in"])
        self.assertIn("needs a null in column", summary_text(r))

    def test_m10_still_fails_and_names_the_null_column(self):
        r = _run("M10")
        self.assertEqual((r["verdict"], r["status"]), ("FAIL", "FAIL_DIVERGENCE"))
        self.assertEqual(r["counterexample"]["needs_null_in"], ["PLAYER_ID"])
        self.assertIn("needs a null in column PLAYER_ID", summary_text(r))

    def test_m09_inputs_are_keyed_and_difference_needs_null_keys(self):
        d = next(CASES.glob("M09_*"))
        spec = importlib.util.spec_from_file_location("m09_before", d / "before.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        self.assertEqual(keyed_frame_params(mod._replace_rows), ["indexed"])
        r = _run("M09")
        self.assertLessEqual(r["inputs_old_crashed"], 3)   # was 29 of 45: old code ran on an unindexed frame with Int64 NA
        legal = _run("M09", {"a": {"kind": "int", "not_null": True}, "b": "float", "c": "str"})
        self.assertEqual(legal["verdict"], "PASS")   # no difference when the key is never null: PASS with a caveat
        self.assertTrue(legal.get("caveat"))

    def test_m12_only_nullable_int64_is_unsure_not_fail(self):
        r = _run("M12")
        self.assertEqual((r["verdict"], r["status"]), ("INCONCLUSIVE", "UNSURE"))
        self.assertIn("Int64", r["reason"])
        self.assertIn("counterexample", r)


if __name__ == "__main__":
    unittest.main()
