from __future__ import annotations
import numpy as np
import polars as pl

SEASON_FULL_GAMES = 20

def _f(df: pl.DataFrame, col: str) -> np.ndarray:
    """A column as float64 with nulls as NaN (what pandas' astype(float) gives)."""
    s = df.get_column(col)
    if s.dtype == pl.Boolean:
        s = s.cast(pl.Float64)
    return s.cast(pl.Float64).fill_null(float("nan")).to_numpy().astype(np.float64, copy=False)

def _clip_lower(x, lower: float):
    """Series.clip(lower=...): values >= lower (and NaN) kept, the rest -> lower."""
    return np.where(np.isnan(x) | (x >= lower), x, lower)

def _clip_upper(x, upper: float):
    return np.where(np.isnan(x) | (x <= upper), x, upper)

def _season_factor(cols: dict[str, np.ndarray], n: int):
    if "SEASON_GAMES" not in cols:
        return np.ones(n)
    f = _clip_upper(_clip_lower(cols["SEASON_GAMES"], 0), SEASON_FULL_GAMES) / SEASON_FULL_GAMES
    return np.where(np.isnan(f), 1.0, f)

def _weighted_metric(cols: dict[str, np.ndarray], n: int, col_weights: dict[str, float],
                     prefix: str = "NORM_") -> np.ndarray:
    factor = _season_factor(cols, n)
    total = sum(abs(w) for w in col_weights.values() if w)
    if total == 0:
        return np.full(n, np.nan)
    acc = np.zeros(n)
    any_valid = np.zeros(n, dtype=bool)
    for col, w in col_weights.items():
        norm_col = f"{prefix}{col}"
        if not w or norm_col not in cols:
            continue
        weight = w * factor if "_SEASON_" in col else w
        x = cols[norm_col]
        acc = acc + np.where(np.isnan(x), 0.0, x) * weight
        any_valid = any_valid | ~np.isnan(x)
    return np.where(any_valid, acc / total, np.nan)

def weighted_metric(df: pl.DataFrame, col_weights: dict[str, float], prefix: str = "NORM_") -> np.ndarray:
    """Sum(w · NORM_col) / Sum(|w|); NaN components contribute 0, rows where
    every weighted component is NaN stay NaN. Season-window columns are scaled
    per row by season_factor (their weight grows with the games behind them).
    ``prefix`` picks the scale: NORM_ (standardized) or RARE_ (rarity)."""
    cols = {c: _f(df, c) for c in df.columns if c.startswith(prefix) or c == "SEASON_GAMES"}
    return _weighted_metric(cols, df.height, col_weights, prefix)
