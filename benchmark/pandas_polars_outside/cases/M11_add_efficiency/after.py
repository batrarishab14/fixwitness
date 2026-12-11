from __future__ import annotations
import numpy as np
import polars as pl

LEAGUE_FG_PCT = 0.471

LEAGUE_FT_PCT = 0.783

EFFICIENCY = {"EFF_FG": ("FGM", "FGA", LEAGUE_FG_PCT), "EFF_FT": ("FTM", "FTA", LEAGUE_FT_PCT)}

def _f(df: pl.DataFrame, col: str) -> np.ndarray:
    """A column as float64 with nulls as NaN (what pandas' astype(float) gives)."""
    s = df.get_column(col)
    if s.dtype == pl.Boolean:
        s = s.cast(pl.Float64)
    return s.cast(pl.Float64).fill_null(float("nan")).to_numpy().astype(np.float64, copy=False)

def _with(df: pl.DataFrame, cols: dict[str, np.ndarray]) -> pl.DataFrame:
    return df.with_columns([pl.Series(k, np.asarray(v, dtype=np.float64), dtype=pl.Float64)
                            for k, v in cols.items()])

def add_efficiency(df: pl.DataFrame) -> pl.DataFrame:
    """EFF_FG / EFF_FT (makes above the league rate on the same attempts) on a
    box-score frame; returned as is when it already carries them."""
    if all(name in df.columns for name in EFFICIENCY):
        return df
    return _with(df, {name: _f(df, made) - p * _f(df, att) for name, (made, att, p) in EFFICIENCY.items()})
