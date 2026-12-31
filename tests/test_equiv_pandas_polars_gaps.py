import tempfile
import textwrap
import unittest
from pathlib import Path

from fixwitness.equiv.engine import verify_change

try:
    import pandas  # noqa: F401
except ImportError:
    pandas = None

try:
    import polars  # noqa: F401
except ImportError:
    polars = None


@unittest.skipIf(pandas is None, "pandas not installed")
class PandasPolarsGapTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def write(self, name: str, body: str) -> Path:
        p = Path(self.tmp.name) / name
        p.write_text(textwrap.dedent(body), encoding="utf-8")
        return p

    # --- G1: Dict / config arguments ---

    def test_g1_dict_config_divergent(self):
        """Input pair: rescale(df, cfg) with nested cfg['scale'][col]['factor'];
        differs when factor == 0 (old returns NaN, new returns 0.0)."""
        old = self.write(
            "old_g1.py",
            """
            import numpy as np
            import pandas as pd

            def rescale(df: pd.DataFrame, cfg: dict) -> pd.DataFrame:
                out = pd.DataFrame(index=df.index)
                for col, spec in cfg["scale"].items():
                    if col in df.columns:
                        f = spec["factor"]
                        out[f"SCALED_{col}"] = (df[col] - spec["offset"]) / f if f else np.nan
                return out
            """,
        )
        new = self.write(
            "new_g1.py",
            """
            import pandas as pd

            def rescale(df: pd.DataFrame, cfg: dict) -> pd.DataFrame:
                out = pd.DataFrame(index=df.index)
                for col, spec in cfg["scale"].items():
                    if col in df.columns:
                        f = spec["factor"]
                        out[f"SCALED_{col}"] = (df[col] - spec["offset"]) / f if f else 0.0
                return out
            """,
        )
        res = verify_change(f"{new}:rescale", before_path=f"{old}:rescale")
        self.assertEqual(res["status"], "FAIL_DIVERGENCE")
        self.assertIn("counterexample", res)

    def test_g1_dict_config_equivalent(self):
        old = self.write(
            "old_g1_eq.py",
            """
            import pandas as pd

            def rescale(df: pd.DataFrame, cfg: dict) -> pd.DataFrame:
                out = pd.DataFrame(index=df.index)
                for col, spec in cfg["scale"].items():
                    if col in df.columns:
                        out[f"SCALED_{col}"] = (df[col] - spec["offset"]) / spec["factor"]
                return out
            """,
        )
        new = self.write(
            "new_g1_eq.py",
            """
            import pandas as pd

            def rescale(df: pd.DataFrame, cfg: dict) -> pd.DataFrame:
                out = pd.DataFrame(index=df.index)
                for col, spec in cfg["scale"].items():
                    if col in df.columns:
                        out[f"SCALED_{col}"] = df[col].sub(spec["offset"]).div(spec["factor"])
                return out
            """,
        )
        res = verify_change(f"{new}:rescale", before_path=f"{old}:rescale")
        self.assertEqual(res["status"], "PASS")

    def test_g1_dict_config_unprovable_stays_unsure(self):
        old = self.write(
            "old_g1_unk.py",
            """
            import pandas as pd

            def opaque_cfg(df: pd.DataFrame, cfg: dict) -> pd.DataFrame:
                k = df["a"].iloc[0] if len(df) else "missing"
                return df.assign(val=cfg[k])
            """,
        )
        new = self.write(
            "new_g1_unk.py",
            """
            import pandas as pd

            def opaque_cfg(df: pd.DataFrame, cfg: dict) -> pd.DataFrame:
                k = df["a"].iloc[0] if len(df) else "missing"
                return df.assign(val=cfg.get(k))
            """,
        )
        res = verify_change(f"{new}:opaque_cfg", before_path=f"{old}:opaque_cfg")
        self.assertEqual(res["status"], "UNSURE")

    # --- G2: Second frame and edge values ---

    def test_g2_join_and_zero_denom_divergent(self):
        """Input pair: merge_ratio(left_df, right_df) differs when inner join changes to left join."""
        old = self.write(
            "old_g2.py",
            """
            import pandas as pd

            def merge_ratio(left_df: pd.DataFrame, right_df: pd.DataFrame) -> pd.DataFrame:
                m = left_df[["item_id", "qty"]].merge(right_df[["item_id", "qty"]].rename(columns={"qty": "denom"}), on="item_id")
                m["ratio"] = (m["qty"] / m["denom"].replace(0, float("nan"))).fillna(0.0)
                return m[["item_id", "ratio"]]
            """,
        )
        new = self.write(
            "new_g2.py",
            """
            import pandas as pd

            def merge_ratio(left_df: pd.DataFrame, right_df: pd.DataFrame) -> pd.DataFrame:
                m = left_df[["item_id", "qty"]].merge(right_df[["item_id", "qty"]].rename(columns={"qty": "denom"}), on="item_id", how="left")
                m["ratio"] = (m["qty"] / m["denom"].replace(0, float("nan"))).fillna(0.0)
                return m[["item_id", "ratio"]]
            """,
        )
        res = verify_change(f"{new}:merge_ratio", before_path=f"{old}:merge_ratio")
        self.assertEqual(res["status"], "FAIL_DIVERGENCE")
        self.assertIn("counterexample", res)

    def test_g2_join_and_zero_denom_equivalent(self):
        old = self.write(
            "old_g2_eq.py",
            """
            import pandas as pd

            def merge_ratio(left_df: pd.DataFrame, right_df: pd.DataFrame) -> pd.DataFrame:
                m = left_df[["item_id", "qty"]].merge(right_df[["item_id", "qty"]].rename(columns={"qty": "denom"}), on="item_id", how="inner")
                m["ratio"] = (m["qty"] / m["denom"].replace(0, float("nan"))).fillna(0.0)
                return m[["item_id", "ratio"]]
            """,
        )
        new = self.write(
            "new_g2_eq.py",
            """
            import pandas as pd

            def merge_ratio(left_df: pd.DataFrame, right_df: pd.DataFrame) -> pd.DataFrame:
                m = pd.merge(left_df[["item_id", "qty"]], right_df[["item_id", "qty"]].rename(columns={"qty": "denom"}), on="item_id")
                m["ratio"] = (m["qty"] / m["denom"].replace(0, float("nan"))).fillna(0.0)
                return m[["item_id", "ratio"]]
            """,
        )
        res = verify_change(f"{new}:merge_ratio", before_path=f"{old}:merge_ratio")
        self.assertIn(res["status"], ("PASS", "UNSURE"), res)   # never a difference
        if res["status"] == "UNSURE":
            self.assertIn("cannot tell", res["reason"])

    def test_g2_unprovable_callable_arg_stays_unsure(self):
        old = self.write(
            "old_g2_unk.py",
            """
            import pandas as pd

            def apply_hook(left_df: pd.DataFrame, right_df: pd.DataFrame, hook) -> pd.DataFrame:
                return hook(left_df, right_df)
            """,
        )
        new = self.write(
            "new_g2_unk.py",
            """
            import pandas as pd

            def apply_hook(left_df: pd.DataFrame, right_df: pd.DataFrame, hook) -> pd.DataFrame:
                return hook(right_df, left_df)
            """,
        )
        res = verify_change(f"{new}:apply_hook", before_path=f"{old}:apply_hook")
        self.assertIn(res["status"], ("UNSURE", "NEEDS_SCHEMA"))  # never PASS or FAIL: no column or callable can be built

    # --- G3: Schema inference ---

    def test_g3_axis_reduction_divergent(self):
        """Input pair: top_k_cols(matrix_df, k) differs on tie-breaking (keep='first' vs keep='last')."""
        old = self.write(
            "old_g3.py",
            """
            import pandas as pd

            def top_k_cols(matrix_df: pd.DataFrame, k: int) -> list[str]:
                return matrix_df.max().nlargest(k).index.tolist()
            """,
        )
        new = self.write(
            "new_g3.py",
            """
            import pandas as pd

            def top_k_cols(matrix_df: pd.DataFrame, k: int) -> list[str]:
                return matrix_df.max().nlargest(k, keep="last").index.tolist()
            """,
        )
        res = verify_change(f"{new}:top_k_cols", before_path=f"{old}:top_k_cols")
        self.assertEqual(res["status"], "FAIL_DIVERGENCE")
        self.assertIn("counterexample", res)

    def test_g3_axis_reduction_equivalent(self):
        old = self.write(
            "old_g3_eq.py",
            """
            import pandas as pd

            def top_k_cols(matrix_df: pd.DataFrame, k: int) -> list[str]:
                return matrix_df.max().nlargest(k).index.tolist()
            """,
        )
        new = self.write(
            "new_g3_eq.py",
            """
            import pandas as pd

            def top_k_cols(matrix_df: pd.DataFrame, k: int) -> list[str]:
                return list(matrix_df.max().nlargest(k).index)
            """,
        )
        res = verify_change(f"{new}:top_k_cols", before_path=f"{old}:top_k_cols")
        self.assertEqual(res["status"], "PASS")

    def test_g3_unprovable_schema_stays_needs_schema(self):
        old = self.write(
            "old_g3_unk.py",
            """
            import pandas as pd

            def passthrough(df: pd.DataFrame) -> pd.DataFrame:
                return df.copy()
            """,
        )
        new = self.write(
            "new_g3_unk.py",
            """
            import pandas as pd

            def passthrough(df: pd.DataFrame) -> pd.DataFrame:
                return df
            """,
        )
        res = verify_change(f"{new}:passthrough", before_path=f"{old}:passthrough")
        self.assertEqual(res["status"], "NEEDS_SCHEMA")

    # --- G4: Module constants & typed dict weights ---

    def test_g4_module_const_and_weights_divergent(self):
        """Input pair: score_targets(df) uses module-level list TARGET_COLS;
        differs when division-by-zero handling changes."""
        old = self.write(
            "old_g4.py",
            """
            import numpy as np
            import pandas as pd

            TARGET_COLS = ["ALPHA", "BETA"]

            def score_targets(df: pd.DataFrame) -> pd.DataFrame:
                out = df.copy()
                for c in TARGET_COLS:
                    out[f"PCT_{c}"] = np.where(out[c] > 0, 1.0 / out[c].replace(0, np.nan), np.nan)
                return out
            """,
        )
        new = self.write(
            "new_g4.py",
            """
            import numpy as np
            import pandas as pd

            TARGET_COLS = ["ALPHA", "BETA"]

            def score_targets(df: pd.DataFrame) -> pd.DataFrame:
                out = df.copy()
                for c in TARGET_COLS:
                    out[f"PCT_{c}"] = np.where(out[c] > 0, 1.0 / out[c].replace(0, np.nan), 0.0)
                return out
            """,
        )
        res = verify_change(f"{new}:score_targets", before_path=f"{old}:score_targets")
        self.assertEqual(res["status"], "FAIL_DIVERGENCE")
        self.assertIn("counterexample", res)

    def test_g4_module_const_and_weights_equivalent(self):
        old = self.write(
            "old_g4_eq.py",
            """
            import pandas as pd

            TARGET_COLS = ["ALPHA", "BETA"]

            def sum_targets(df: pd.DataFrame, weights: dict[str, float], prefix: str = "NORM_") -> pd.Series:
                acc = pd.Series(0.0, index=df.index)
                for c in TARGET_COLS:
                    col = f"{prefix}{c}"
                    if col in df.columns:
                        acc = acc + df[col].fillna(0.0) * weights.get(c, 0.0)
                return acc
            """,
        )
        new = self.write(
            "new_g4_eq.py",
            """
            import pandas as pd

            TARGET_COLS = ["ALPHA", "BETA"]

            def sum_targets(df: pd.DataFrame, weights: dict[str, float], prefix: str = "NORM_") -> pd.Series:
                acc = pd.Series(0.0, index=df.index)
                for c in TARGET_COLS:
                    col = f"{prefix}{c}"
                    if col in df.columns:
                        acc = acc + weights.get(c, 0.0) * df[col].fillna(0.0)
                return acc
            """,
        )
        res = verify_change(f"{new}:sum_targets", before_path=f"{old}:sum_targets")
        # the changed line sits behind `if col in df.columns` with a computed column name: no generated input has such a
        # column, so no input ran the changed line and a PASS would claim more than was tested
        self.assertEqual(res["status"], "UNSURE")

    def test_g4_unprovable_dynamic_column_stays_unsure(self):
        old = self.write(
            "old_g4_unk.py",
            """
            import pandas as pd

            def dynamic_lookup(df: pd.DataFrame, extra_obj) -> pd.Series:
                return df[extra_obj.col_name]
            """,
        )
        new = self.write(
            "new_g4_unk.py",
            """
            import pandas as pd

            def dynamic_lookup(df: pd.DataFrame, extra_obj) -> pd.Series:
                return df[extra_obj.col_name] * 2
            """,
        )
        res = verify_change(f"{new}:dynamic_lookup", before_path=f"{old}:dynamic_lookup")
        self.assertIn(res["status"], ("UNSURE", "NEEDS_SCHEMA"))  # the column name is read from an object: not provable
