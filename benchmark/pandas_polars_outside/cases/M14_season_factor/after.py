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

def season_factor(df: pl.DataFrame) -> np.ndarray:
    """min(SEASON_GAMES, SEASON_FULL_GAMES) / SEASON_FULL_GAMES per row: how much
    of its weight the season window gets (1 where the count is unknown)."""
    cols = {"SEASON_GAMES": _f(df, "SEASON_GAMES")} if "SEASON_GAMES" in df.columns else {}
    return _season_factor(cols, df.height)
