"""Regression tests."""
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from fixwitness.equiv.engine import verify_change
from fixwitness.equiv.generate import generate_inputs

try:
    import pandas  # noqa: F401
except ImportError:
    pandas = None

H = "import pandas as pd\n"
LOOKUP = H + "def g(df: pd.DataFrame, team_id: int, column: str):\n    r = df.loc[df['team_id'] == team_id, column]\n    return {} if not r.empty else None\n"
RAW = H + ("def raw(df: pd.DataFrame, cats: list[str]):\n    return {{int(r['team_id']): {{c: float(r[c]) for c in cats if c in df.columns and {}}} "
           "for _, r in df.iterrows()}}\n")
DELTA = H + ("def delta(end_df: pd.DataFrame, start_df: pd.DataFrame):\n    s = start_df{}\n"
             "    m = end_df.merge(s, on='team_id', suffixes=('_end', '_start'))\n"
             "    return pd.DataFrame({{'team_id': m['team_id'], 'pts': m['pts_end'] - m['pts_start']}})\n")
INT2 = {"team_id": "int", "pts": "int"}


@unittest.skipUnless(pandas, "pandas needed")
class _Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def check(self, old, new, expect, schema=INT2):
        files = []
        for name, body in (("old.py", old), ("new.py", new)):
            p = Path(self.tmp.name) / name
            p.write_text(textwrap.dedent(body), encoding="utf-8")
            files.append(str(p))
        res = verify_change(files[1], None, files[0], schema=schema)
        if expect == "NEVER_DIFFERENT":   # harmless, but no input can prove every changed part matters
            self.assertIn(res["status"], ("PASS", "UNSURE"), res)
            if res["status"] != "PASS":
                self.assertIn("cannot tell", res["reason"])
            return
        self.assertEqual(res["status"], expect, res)


class Misses(_Base):
    def test_n10_mean_to_median_int(self):
        f = H + "def f(df: pd.DataFrame):\n    return df.groupby('team_id', as_index=False)['pts'].{}()\n"
        self.check(f.format("mean"), f.format("median"), "FAIL_DIVERGENCE")

    def test_f07_first_to_last_on_bound_key(self):
        self.check(LOOKUP.format("float(r.iloc[0])"), LOOKUP.format("float(r.iloc[-1])"), "FAIL_DIVERGENCE")

    def test_f08_first_to_sum_on_bound_key(self):
        self.check(LOOKUP.format("float(r.iloc[0])"), LOOKUP.format("float(r.sum())"), "FAIL_DIVERGENCE")

    def test_f10_notna_to_gt_zero(self):
        s = {"team_id": "int", "cat_a": "float", "cat_b": "float"}
        self.check(RAW.format("not pd.isna(r[c])"), RAW.format("r[c] > 0"), "FAIL_DIVERGENCE", s)

    def test_jk3_drop_duplicates_on_second_frame(self):
        self.check(DELTA.format(""), DELTA.format(".drop_duplicates('team_id', keep='last')"), "FAIL_DIVERGENCE")

    def test_nn2_notna_to_true(self):
        s = {"team_id": "int", "cat_a": "float", "cat_b": "float"}
        self.check(RAW.format("not pd.isna(r[c])"), RAW.format("True"), "FAIL_DIVERGENCE", s)


class Controls(_Base):
    def test_mean_vs_agg_mean(self):
        f = H + "def f(df: pd.DataFrame):\n    return df.groupby('team_id', as_index=False)['pts']{}\n"
        self.check(f.format(".mean()"), f.format(".agg('mean')"), "PASS")

    def test_iloc0_vs_head1(self):
        self.check(LOOKUP.format("float(r.iloc[0])"), LOOKUP.format("float(r.head(1).iloc[0])"), "NEVER_DIFFERENT")

    def test_unique_join_swapped(self):
        j = H + "def j(a: pd.DataFrame, b: pd.DataFrame):\n    return {}[['team_id']].sort_values('team_id').reset_index(drop=True)\n"
        x = "a.drop_duplicates('team_id').merge(b.drop_duplicates('team_id'), on='team_id')"
        y = "b.drop_duplicates('team_id').merge(a.drop_duplicates('team_id'), on='team_id')"
        self.check(j.format(x), j.format(y), "PASS")

    def test_fillna_vs_where(self):
        old = H + "def w(df: pd.DataFrame):\n    return df['pts'].fillna(0)\n"
        new = H + "def w(df: pd.DataFrame):\n    return df['pts'].where(df['pts'].notna(), 0)\n"
        self.check(old, new, "PASS", {"team_id": "int", "pts": "float"})

    def test_sum_vs_groupby_sum(self):
        old = H + "def s(df: pd.DataFrame):\n    return float(df['pts'].sum())\n"
        new = H + "def s(df: pd.DataFrame):\n    return float(df.groupby(df['pts'].isna())['pts'].sum().sum())\n"
        self.check(old, new, "NEVER_DIFFERENT")

    def test_non_matching_key_stays_pass(self):
        k = H + "def k(df: pd.DataFrame, team_id: int):\n    r = df.loc[df['team_id'] == -12345, 'pts']\n    return {} if not r.empty else None\n"
        self.check(k.format("float(r.iloc[0])"), k.format("float(r.iloc[-1])"), "UNSURE")   # no row matches, so nothing is compared

    def test_max_vs_agg_max(self):
        f = H + "def f(df: pd.DataFrame):\n    return df.groupby('team_id', as_index=False)['pts']{}\n"
        self.check(f.format(".max()"), f.format(".agg('max')"), "PASS")


class Generator(unittest.TestCase):
    def test_deterministic_and_bounded(self):
        s = {"team_id": "int", "pts": "int"}
        a, b = generate_inputs(s, None, 3), generate_inputs(s, None, 3)
        self.assertEqual(a, b)
        self.assertEqual(len(a), 69)                     # 67 on main 2bff532: +2 (skewed repeated key, bound-key table)
        self.assertEqual(len(generate_inputs({"a": "str", "b": "float"}, None, 3)), 67)   # no int column: unchanged


if __name__ == "__main__":
    unittest.main()
