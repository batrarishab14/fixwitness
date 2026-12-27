"""Python input-generator gaps: cutoff-straddling dates, missing columns, independent second frames."""
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from fixwitness.equiv.adapter import Table
from fixwitness.equiv.callargs import frame_variants, has_column_check
from fixwitness.equiv.engine import verify_change
from fixwitness.equiv.generate import extract_date_cutoffs

try:
    import pandas  # noqa: F401
except ImportError:
    pandas = None
try:
    import polars  # noqa: F401
except ImportError:
    polars = None


class _Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def check(self, old: str, new: str, expect: str):
        files = []
        for name, body in (("old.py", old), ("new.py", new)):
            p = Path(self.tmp.name) / name
            p.write_text(textwrap.dedent(body), encoding="utf-8")
            files.append(str(p))
        res = verify_change(files[1], None, files[0])
        if expect == "NEVER_DIFFERENT":   # harmless, but no input can prove every changed part matters
            self.assertIn(res["status"], ("PASS", "UNSURE"), res)
            if res["status"] != "PASS":
                self.assertIn("cannot tell", res["reason"])
            return
        self.assertEqual(res["status"], expect, res)


PD_DATE = """
    from datetime import date
    import pandas as pd
    def drop_stale(players: pd.DataFrame, as_of: date) -> pd.DataFrame:
        cutoff = pd.Timestamp(as_of) - pd.DateOffset({off})
        last = players.groupby("PLAYER_ID")["GAME_DATE"].transform("max")
        return players[last > cutoff].reset_index(drop=True)
"""
PD_COL = """
    import math
    import pandas as pd
    SCHEMA = {{"a": "int", "b": "float"}}
    def first_num(df: pd.DataFrame) -> float:
        if "b" not in df.columns:
            return {dflt}
        return float(pd.to_numeric(df["b"], errors="coerce").iloc[0]) if len(df) else 0.0
"""
PD_DELTA = """
    from typing import Optional
    import pandas as pd
    SCHEMA = {{"team_id": "int", "PTS": "int"}}
    def compute_delta(end_df: pd.DataFrame, start_df: Optional[pd.DataFrame]) -> pd.DataFrame:
        if start_df is None or start_df.empty:
            return end_df.copy()
        m = end_df.merge(start_df, on="team_id", suffixes=("_end", "_start"))
        return pd.DataFrame({{"team_id": m["team_id"], "PTS": m["{a}"] - m["{b}"]}})
"""


@unittest.skipUnless(pandas, "pandas needed")
class PandasGaps(_Base):
    def test_date_offset_mutation_caught(self):
        self.check(PD_DATE.format(off="years=2"), PD_DATE.format(off="years=1"), "FAIL_DIVERGENCE")

    def test_date_offset_equivalent_refactor_passes(self):
        self.check(PD_DATE.format(off="years=2"), PD_DATE.format(off="months=24"), "PASS")

    def test_missing_column_default_mutation_caught(self):
        self.check(PD_COL.format(dflt="math.nan"), PD_COL.format(dflt="0.0"), "FAIL_DIVERGENCE")

    def test_missing_column_refactor_passes(self):
        old = """
            import pandas as pd
            def safe_sum(df: pd.DataFrame) -> int:
                if "amount" not in df.columns:
                    return 0
                return int(df["amount"].fillna(0).sum())
        """
        new = """
            import pandas as pd
            def safe_sum(df: pd.DataFrame) -> int:
                s = df.get("amount")
                return 0 if s is None else int(s.fillna(0).sum())
        """
        self.check(old, new, "NEVER_DIFFERENT")

    def test_second_frame_sign_flip_caught(self):
        self.check(PD_DELTA.format(a="PTS_end", b="PTS_start"), PD_DELTA.format(a="PTS_start", b="PTS_end"), "FAIL_DIVERGENCE")

    def test_second_frame_refactor_passes(self):
        new = """
            from typing import Optional
            import pandas as pd
            SCHEMA = {"team_id": "int", "PTS": "int"}
            def compute_delta(end_df: pd.DataFrame, start_df: Optional[pd.DataFrame]) -> pd.DataFrame:
                if start_df is None or len(start_df) == 0:
                    return end_df.copy()
                m = pd.merge(end_df, start_df, on="team_id", suffixes=("_end", "_start"))
                out = m[["team_id"]].copy()
                out["PTS"] = m["PTS_end"].sub(m["PTS_start"])
                return out
        """
        self.check(PD_DELTA.format(a="PTS_end", b="PTS_start"), new, "PASS")


@unittest.skipUnless(polars, "polars needed")
class PolarsGaps(_Base):
    def test_duration_cutoff_mutation_caught(self):
        t = """
            from datetime import date
            import polars as pl
            def filter_window(df: pl.DataFrame, as_of: date) -> pl.DataFrame:
                return df.filter(pl.col("event_date") > pl.lit(as_of) - pl.duration(days={d}))
        """
        self.check(t.format(d=30), t.format(d=60), "FAIL_DIVERGENCE")

    def test_missing_column_mutation_caught(self):
        t = """
            import polars as pl
            SCHEMA = {{"id": "int", "val": "float"}}
            def pick_col(df: pl.DataFrame) -> pl.DataFrame:
                if "score" not in df.columns:
                    return df.with_columns(pl.lit({v}).alias("score"))
                return df
        """
        self.check(t.format(v=-1), t.format(v=0), "FAIL_DIVERGENCE")

    def test_second_frame_sign_flip_caught(self):
        t = """
            import polars as pl
            SCHEMA = {{"team_id": "int", "pts": "int"}}
            def delta_pl(end_df: pl.DataFrame, start_df: pl.DataFrame) -> pl.DataFrame:
                m = end_df.join(start_df, on="team_id", suffix="_start")
                return m.select("team_id", ({a} - {b}).alias("delta"))
        """
        self.check(t.format(a='pl.col("pts")', b='pl.col("pts_start")'),
                   t.format(a='pl.col("pts_start")', b='pl.col("pts")'), "FAIL_DIVERGENCE")


class Units(unittest.TestCase):
    def test_no_offset_extracts_nothing(self):
        self.assertEqual(extract_date_cutoffs("def f(df):\n    return df[df['x'] > 0]\n"), ([], []))

    def test_offset_extracts_straddle(self):
        d, ts = extract_date_cutoffs("import pandas as pd\nc = pd.Timestamp('2024-01-01') - pd.DateOffset(years=2)\n")
        self.assertTrue(d and ts)

    def test_plain_function_has_no_variants(self):
        def plain(df):
            return df
        self.assertFalse(has_column_check(plain))
        self.assertEqual(frame_variants(plain, [Table(["a", "b"], [(1, 2)])]), [])


if __name__ == "__main__":
    unittest.main()
