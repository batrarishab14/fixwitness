from __future__ import annotations
import numpy as np
import polars as pl

RARITY_GRID = np.round(np.linspace(-4.0, 4.0, 161), 2)

def _f(df: pl.DataFrame, col: str) -> np.ndarray:
    """A column as float64 with nulls as NaN (what pandas' astype(float) gives)."""
    s = df.get_column(col)
    if s.dtype == pl.Boolean:
        s = s.cast(pl.Float64)
    return s.cast(pl.Float64).fill_null(float("nan")).to_numpy().astype(np.float64, copy=False)

def _frame(cols: dict[str, np.ndarray], height: int) -> pl.DataFrame:
    return pl.DataFrame({k: pl.Series(k, np.asarray(v, dtype=np.float64), dtype=pl.Float64)
                         for k, v in cols.items()}, height=height)

def rarity_scores(values: np.ndarray, quantiles: list[float]) -> np.ndarray:
    """Normal score of each value by its rank in the reference season:
    ``quantiles`` are the season's values at the normal scores RARITY_GRID. A
    value the season repeats (a tie over several grid points) gets the middle
    of its stretch. Rising, and bounded by the grid's ends. NaN stays NaN."""
    q = np.asarray(quantiles, dtype=float)
    v = np.asarray(values, dtype=float)
    lo = np.searchsorted(q, v, side="left")
    hi = np.searchsorted(q, v, side="right")
    last = len(q) - 1
    left = np.clip(lo - 1, 0, last)
    right = np.clip(lo, 0, last)
    span = q[right] - q[left]
    frac = np.divide(v - q[left], span, out=np.zeros_like(v), where=span > 0)
    between = RARITY_GRID[left] + frac * (RARITY_GRID[right] - RARITY_GRID[left])
    tied = (RARITY_GRID[np.clip(lo, 0, last)] + RARITY_GRID[np.clip(hi - 1, 0, last)]) / 2.0
    out = np.where(hi > lo, tied, between)
    return np.where(np.isnan(v), np.nan, out)

def _rarity_normalize(df: pl.DataFrame, calibration: dict) -> dict[str, np.ndarray]:
    return {f"RARE_{col}": rarity_scores(_f(df, col), quantiles)
            for col, quantiles in calibration.get("rarity", {}).items() if col in df.columns}

def rarity_normalize(df: pl.DataFrame, calibration: dict) -> pl.DataFrame:
    """RARE_<col> = the column's value as a normal score of its rank in the
    reference season (the bust side's scale)."""
    return _frame(_rarity_normalize(df, calibration), df.height)
