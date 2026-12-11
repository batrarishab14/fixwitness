from __future__ import annotations
import numpy as np
import polars as pl

def _f(df: pl.DataFrame, col: str) -> np.ndarray:
    """A column as float64 with nulls as NaN (what pandas' astype(float) gives)."""
    s = df.get_column(col)
    if s.dtype == pl.Boolean:
        s = s.cast(pl.Float64)
    return s.cast(pl.Float64).fill_null(float("nan")).to_numpy().astype(np.float64, copy=False)

def _frame(cols: dict[str, np.ndarray], height: int) -> pl.DataFrame:
    return pl.DataFrame({k: pl.Series(k, np.asarray(v, dtype=np.float64), dtype=pl.Float64)
                         for k, v in cols.items()}, height=height)

def _standardize(df: pl.DataFrame, calibration: dict) -> dict[str, np.ndarray]:
    out: dict[str, np.ndarray] = {}
    n = df.height
    for col, moments in calibration["norm"].items():
        if col not in df.columns:
            continue
        std = moments["std"]
        out[f"NORM_{col}"] = (_f(df, col) - moments["mean"]) / std if std and std > 0 else np.full(n, np.nan)
    return out

def standardize(df: pl.DataFrame, calibration: dict) -> pl.DataFrame:
    """NORM_<col> = (col − mean) / std with the reference season's moments."""
    return _frame(_standardize(df, calibration), df.height)
