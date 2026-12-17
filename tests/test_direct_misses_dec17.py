"""Dev-set regressions for the 17 Dec direct fixes (cases R_021, R_034, R_044 from Gemini AI-edit study 2, written by
Gemini and checked by plain engines; the fixes are tuned on them). R_036 is not here: its label does not reproduce."""
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

try:
    import duckdb  # noqa: F401
    import sqlglot  # noqa: F401
    import pandas  # noqa: F401
    import polars  # noqa: F401
    HAVE = True
except ImportError:
    HAVE = False

if HAVE:
    from fixwitness import sqlequiv
    from fixwitness.equiv.engine import verify_change


def _py(tmp, old, new, schema):
    files = []
    for name, body in (("old.py", old), ("new.py", new)):
        p = Path(tmp) / name
        p.write_text(textwrap.dedent(body), encoding="utf-8")
        files.append(str(p))
    return verify_change(files[1] + ":f", None, files[0] + ":f", schema=schema)["status"]


@unittest.skipUnless(HAVE, "needs duckdb, sqlglot, pandas and polars")
class DirectMisses(unittest.TestCase):
    def test_r021_round_before_or_after_multiply(self):
        schema = {"stock_items": {"item_id": "integer", "unit_cost": "number", "qty": "integer"}}
        old = "select item_id, round(unit_cost, 2) * qty as line_value from stock_items"
        new = "select item_id, round(unit_cost * qty, 2) as line_value from stock_items"
        self.assertEqual(sqlequiv.check_equivalence(old, new, schema)["verdict"], "different")
        same = "select item_id, round(unit_cost, 2) * qty as line_value from stock_items where 1 = 1"
        self.assertEqual(sqlequiv.check_equivalence(old, same, schema)["verdict"], "equivalent")

    def test_r034_round_then_cast_with_nan_crashing_old(self):
        with tempfile.TemporaryDirectory() as tmp:
            h = "import pandas as pd\nimport numpy as np\ndef f(df):\n    out = df.copy()\n    out['wh'] = %s\n    return out\n"
            old = h % "np.trunc(out['kwh'] * 1000.0).astype('int64')"
            bad = h % "(out['kwh'] * 1000.0).round().astype('int64')"
            self.assertEqual(_py(tmp, old, bad, "meter_id=int, kwh=float"), "FAIL_DIVERGENCE")

    def test_r044_sort_without_tie_break_is_compared_in_order(self):
        with tempfile.TemporaryDirectory() as tmp:
            old = "import polars as pl\ndef f(df):\n    return df.sort(['due_days', 'loan_id'])\n"
            bad = "import polars as pl\ndef f(df):\n    return df.sort(['due_days'])\n"
            ok = "import polars as pl\ndef f(df):\n    return df.sort(['due_days', 'loan_id'], descending=[False, False])\n"
            sch = "loan_id=int, member_id=int, due_days=int"
            self.assertEqual(_py(tmp, old, bad, sch), "FAIL_DIVERGENCE")
            self.assertEqual(_py(tmp, old, ok, sch), "PASS")


if __name__ == "__main__":
    unittest.main()
