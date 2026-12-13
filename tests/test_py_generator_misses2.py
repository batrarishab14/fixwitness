"""UNTUNED tests for string literals, prefix vs equality, strip drop, dict keys, date arg cutoffs, and float skew."""
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from fixwitness.equiv.engine import verify_change
from fixwitness.equiv.generate import (
    date_cutoff_tables,
    extract_date_cutoffs,
    float_skew_tables,
    generate_inputs,
    harvest_py_strings,
    string_literal_tables,
)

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

    def check(self, old: str, new: str, expect: str, schema=None):
        files = []
        for name, body in (("old.py", old), ("new.py", new)):
            p = Path(self.tmp.name) / name
            p.write_text(textwrap.dedent(body), encoding="utf-8")
            files.append(str(p))
        res = verify_change(files[1], None, files[0], schema=schema)
        self.assertEqual(res["status"], expect, res)


class MissClasses(_Base):
    # UNTUNED 1: string key literal separator change
    @unittest.skipUnless(pandas, "pandas needed")
    def test_string_key_literal_mismatch(self):
        old = """
            import pandas as pd
            SCHEMA = {"item_id": "str", "mode_tag": "str", "fee": "float"}
            def apply_mode_fee(df: pd.DataFrame) -> pd.DataFrame:
                out = df.copy()
                out["charge"] = 0.0
                out.loc[out["mode_tag"] == "HAZ_9", "charge"] = 15.0 + out["fee"]
                return out.sort_values("item_id").reset_index(drop=True)
        """
        new = old.replace('"HAZ_9"', '"HAZ-9"')
        self.check(old, new, "FAIL_DIVERGENCE")

    # UNTUNED 2: exact equality vs prefix match
    @unittest.skipUnless(polars, "polars needed")
    def test_prefix_vs_equality_mismatch(self):
        old = """
            import polars as pl
            SCHEMA = {"ticket_id": "str", "route_code": "str", "score": "int"}
            def mark_route(df: pl.DataFrame) -> pl.DataFrame:
                return df.with_columns((pl.col("route_code") == "RT_909").fill_null(False).alias("flag")).sort("ticket_id")
        """
        new = """
            import polars as pl
            SCHEMA = {"ticket_id": "str", "route_code": "str", "score": "int"}
            def mark_route(df: pl.DataFrame) -> pl.DataFrame:
                return df.with_columns(pl.col("route_code").str.starts_with("RT_90").fill_null(False).alias("flag")).sort("ticket_id")
        """
        self.check(old, new, "FAIL_DIVERGENCE")

    # UNTUNED 3: strip dropped in pandas -> Polars port
    @unittest.skipUnless(pandas and polars, "pandas and polars needed")
    def test_strip_dropped_in_port(self):
        old = """
            import pandas as pd
            SCHEMA = {"box_id": "str", "depot_code": "str", "mass": "float"}
            def filter_depot(df: pd.DataFrame) -> pd.DataFrame:
                cleaned = df["depot_code"].fillna("").str.strip()
                return df[cleaned == "DEP_ORD"].sort_values("box_id").reset_index(drop=True)
        """
        new = """
            import polars as pl
            SCHEMA = {"box_id": "str", "depot_code": "str", "mass": "float"}
            def filter_depot(df: pl.DataFrame) -> pl.DataFrame:
                return df.filter(pl.col("depot_code") == "DEP_ORD").sort("box_id")
        """
        self.check(old, new, "FAIL_DIVERGENCE")

    # UNTUNED 4: dict-key literal lookup compared with column
    @unittest.skipUnless(polars, "polars needed")
    def test_dict_key_literal_formula_change(self):
        old = """
            import polars as pl
            SCHEMA = {"row_id": "str", "plan": "str", "base_val": "float"}
            FIXWITNESS_ARGS = {"rates": {"platinum": {"mult": 3.0, "add": 4.0}}}
            def score_plan(df: pl.DataFrame, rates: dict) -> pl.DataFrame:
                m = float(rates["platinum"]["mult"])
                a = float(rates["platinum"]["add"])
                expr = pl.when(pl.col("plan") == "platinum").then(pl.col("base_val") * m + a).otherwise(pl.col("base_val")).alias("adj")
                return df.with_columns(expr).sort("row_id")
        """
        new = old.replace("pl.col(\"base_val\") * m + a", "(pl.col(\"base_val\") + a) * m")
        self.check(old, new, "FAIL_DIVERGENCE")

    # UNTUNED 5: date-argument strict vs inclusive boundary
    @unittest.skipUnless(pandas, "pandas needed")
    def test_date_argument_boundary(self):
        old = """
            from datetime import date
            import pandas as pd
            SCHEMA = {"acct_id": "str", "exp_date": "date", "bal": "float"}
            FIXWITNESS_ARGS = {"ref_day": "2026-09-15"}
            def expired_accounts(df: pd.DataFrame, ref_day: date) -> pd.DataFrame:
                return df[df["exp_date"] < ref_day].sort_values("acct_id").reset_index(drop=True)
        """
        new = old.replace("< ref_day", "<= ref_day")
        self.check(old, new, "FAIL_DIVERGENCE")

    # UNTUNED 6: float groupby mean vs median
    @unittest.skipUnless(pandas, "pandas needed")
    def test_float_mean_vs_median(self):
        old = """
            import pandas as pd
            SCHEMA = {"region_id": "str", "latency_ms": "float"}
            def region_latency(df: pd.DataFrame) -> pd.DataFrame:
                if df.empty:
                    return pd.DataFrame(columns=["region_id", "agg_ms"])
                return df.groupby("region_id", as_index=False, sort=True).agg(agg_ms=("latency_ms", "mean")).reset_index(drop=True)
        """
        new = old.replace('"mean"', '"median"')
        self.check(old, new, "FAIL_DIVERGENCE")


class Controls(_Base):
    # UNTUNED control 1: == vs isin of one value
    @unittest.skipUnless(pandas, "pandas needed")
    def test_eq_vs_single_isin_passes(self):
        old = """
            import pandas as pd
            SCHEMA = {"k": "str", "tag": "str"}
            def sel(df: pd.DataFrame) -> pd.DataFrame:
                return df[df["tag"] == "ALPHA_1"].reset_index(drop=True)
        """
        new = """
            import pandas as pd
            SCHEMA = {"k": "str", "tag": "str"}
            def sel(df: pd.DataFrame) -> pd.DataFrame:
                return df[df["tag"].isin(["ALPHA_1"])].reset_index(drop=True)
        """
        self.check(old, new, "PASS")

    # UNTUNED control 2: date cutoff < vs notna & ~(>=)
    @unittest.skipUnless(pandas, "pandas needed")
    def test_date_lt_vs_not_gte_passes(self):
        old = """
            from datetime import date
            import pandas as pd
            SCHEMA = {"k": "str", "d": "date"}
            FIXWITNESS_ARGS = {"ref_day": "2026-09-15"}
            def sel(df: pd.DataFrame, ref_day: date) -> pd.DataFrame:
                return df[df["d"] < ref_day].reset_index(drop=True)
        """
        new = """
            from datetime import date
            import pandas as pd
            SCHEMA = {"k": "str", "d": "date"}
            FIXWITNESS_ARGS = {"ref_day": "2026-09-15"}
            def sel(df: pd.DataFrame, ref_day: date) -> pd.DataFrame:
                return df[df["d"].notna() & ~(df["d"] >= ref_day)].reset_index(drop=True)
        """
        self.check(old, new, "PASS")

    # UNTUNED control 3: float mean written two ways
    @unittest.skipUnless(pandas, "pandas needed")
    def test_float_mean_two_ways_passes(self):
        old = """
            import pandas as pd
            SCHEMA = {"region_id": "str", "latency_ms": "float"}
            def agg_fn(df: pd.DataFrame) -> pd.DataFrame:
                return df.groupby("region_id", as_index=False)["latency_ms"].mean()
        """
        new = """
            import pandas as pd
            SCHEMA = {"region_id": "str", "latency_ms": "float"}
            def agg_fn(df: pd.DataFrame) -> pd.DataFrame:
                return df.groupby("region_id", as_index=False).agg(latency_ms=("latency_ms", "mean"))
        """
        self.check(old, new, "PASS")

    # UNTUNED control 4: literal never matches any column (stays PASS, not UNSURE)
    @unittest.skipUnless(pandas, "pandas needed")
    def test_unmatched_literal_stays_pass(self):
        old = """
            import pandas as pd
            SCHEMA = {"k": "str", "v": "float"}
            def f(df: pd.DataFrame) -> pd.DataFrame:
                return df[df["k"] == "NEVER_PRESENT_TOKEN_999"].reset_index(drop=True)
        """
        new = """
            import pandas as pd
            SCHEMA = {"k": "str", "v": "float"}
            def f(df: pd.DataFrame) -> pd.DataFrame:
                return df[df["k"].isin(["NEVER_PRESENT_TOKEN_999"])].reset_index(drop=True)
        """
        self.check(old, new, "PASS")

    # UNTUNED control 5: Polars lazy vs eager without ties
    @unittest.skipUnless(polars, "polars needed")
    def test_polars_lazy_vs_eager_passes(self):
        old = """
            import polars as pl
            SCHEMA = {"k": "str", "x": "float"}
            def f(df: pl.DataFrame) -> pl.DataFrame:
                return df.filter(pl.col("k") == "TAG_X").with_columns((pl.col("x") * 2.0).alias("y")).sort("k")
        """
        new = """
            import polars as pl
            SCHEMA = {"k": "str", "x": "float"}
            def f(df: pl.DataFrame) -> pl.DataFrame:
                return df.lazy().filter(pl.col("k") == "TAG_X").with_columns((pl.col("x") * 2.0).alias("y")).sort("k").collect()
        """
        self.check(old, new, "PASS")

    # UNTUNED control 6: strip kept in both pandas and Polars
    @unittest.skipUnless(pandas and polars, "pandas and polars needed")
    def test_strip_kept_in_both_passes(self):
        old = """
            import pandas as pd
            SCHEMA = {"box_id": "str", "depot_code": "str"}
            def f(df: pd.DataFrame) -> pd.DataFrame:
                return df[df["depot_code"].fillna("").str.strip() == "DEP_ORD"].sort_values("box_id").reset_index(drop=True)
        """
        new = """
            import polars as pl
            SCHEMA = {"box_id": "str", "depot_code": "str"}
            def f(df: pl.DataFrame) -> pl.DataFrame:
                return df.filter(pl.col("depot_code").fill_null("").str.strip_chars() == "DEP_ORD").sort("box_id")
        """
        self.check(old, new, "PASS")

    # UNTUNED control 7: dict key lookup equivalent refactor
    @unittest.skipUnless(polars, "polars needed")
    def test_dict_lookup_equivalent_passes(self):
        old = """
            import polars as pl
            SCHEMA = {"row_id": "str", "plan": "str", "base_val": "float"}
            FIXWITNESS_ARGS = {"rates": {"platinum": {"mult": 3.0}}}
            def f(df: pl.DataFrame, rates: dict) -> pl.DataFrame:
                m = float(rates["platinum"]["mult"])
                return df.with_columns(pl.when(pl.col("plan") == "platinum").then(pl.col("base_val") * m).otherwise(pl.col("base_val")).alias("adj")).sort("row_id")
        """
        new = """
            import polars as pl
            SCHEMA = {"row_id": "str", "plan": "str", "base_val": "float"}
            FIXWITNESS_ARGS = {"rates": {"platinum": {"mult": 3.0}}}
            def f(df: pl.DataFrame, rates: dict) -> pl.DataFrame:
                m = float(rates.get("platinum", {}).get("mult", 1.0))
                return df.with_columns(pl.when(pl.col("plan") == "platinum").then(pl.col("base_val") * m).otherwise(pl.col("base_val")).alias("adj")).sort("row_id")
        """
        self.check(old, new, "PASS")

    # UNTUNED control 8: underscore/hyphen dual match written two ways
    @unittest.skipUnless(pandas, "pandas needed")
    def test_separator_dual_match_passes(self):
        old = """
            import pandas as pd
            SCHEMA = {"k": "str", "code": "str"}
            def f(df: pd.DataFrame) -> pd.DataFrame:
                return df[df["code"].isin(["HAZ_9", "HAZ-9"])].reset_index(drop=True)
        """
        new = """
            import pandas as pd
            SCHEMA = {"k": "str", "code": "str"}
            def f(df: pd.DataFrame) -> pd.DataFrame:
                return df[(df["code"] == "HAZ_9") | (df["code"] == "HAZ-9")].reset_index(drop=True)
        """
        self.check(old, new, "PASS")


class DeterminismAndBounds(unittest.TestCase):
    # UNTUNED determinism & table bound check
    def test_deterministic_and_within_10_table_bound(self):
        schema = {"k": "str", "code": "str", "d": "date", "val": "float"}
        src = 'df[df["code"] == "HAZ_9"]'
        u1, by_c1 = harvest_py_strings(src)
        u2, by_c2 = harvest_py_strings(src)
        self.assertEqual((u1, by_c1), (u2, by_c2))
        d_cuts, ts_cuts = extract_date_cutoffs(src, extra_cutoffs=[__import__("datetime").date(2026, 9, 15)])
        extra1 = float_skew_tables(schema) + string_literal_tables(schema, u1, by_c1) + date_cutoff_tables(schema, d_cuts, ts_cuts)
        extra2 = float_skew_tables(schema) + string_literal_tables(schema, u2, by_c2) + date_cutoff_tables(schema, d_cuts, ts_cuts)
        self.assertEqual(extra1, extra2)
        self.assertLessEqual(len(extra1), 10)
        self.assertEqual(generate_inputs(schema, None, 3), generate_inputs(schema, None, 3))


if __name__ == "__main__":
    unittest.main()
