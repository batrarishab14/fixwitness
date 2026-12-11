from __future__ import annotations
import numpy as np
import polars as pl

LEAGUE_FG_PCT = 0.471

LEAGUE_FT_PCT = 0.783

EFFICIENCY = {"EFF_FG": ("FGM", "FGA", LEAGUE_FG_PCT), "EFF_FT": ("FTM", "FTA", LEAGUE_FT_PCT)}

ERR_TARGETS = ["PTS", "REB", "AST", "FG3M", "STL", "BLK", "FGM", "FGA", "FTM", "FTA"]

def _f(df: pl.DataFrame, col: str) -> np.ndarray:
    """A column as float64 with nulls as NaN (what pandas' astype(float) gives)."""
    s = df.get_column(col)
    if s.dtype == pl.Boolean:
        s = s.cast(pl.Float64)
    return s.cast(pl.Float64).fill_null(float("nan")).to_numpy().astype(np.float64, copy=False)

def _nan_if_zero(x):
    """Series.replace(0.0, np.nan)."""
    return np.where(x == 0.0, np.nan, x)

def _with(df: pl.DataFrame, cols: dict[str, np.ndarray]) -> pl.DataFrame:
    return df.with_columns([pl.Series(k, np.asarray(v, dtype=np.float64), dtype=pl.Float64)
                            for k, v in cols.items()])

def add_efficiency(df: pl.DataFrame) -> pl.DataFrame:
    """EFF_FG / EFF_FT (makes above the league rate on the same attempts) on a
    box-score frame; returned as is when it already carries them."""
    if all(name in df.columns for name in EFFICIENCY):
        return df
    return _with(df, {name: _f(df, made) - p * _f(df, att) for name, (made, att, p) in EFFICIENCY.items()})

def add_errors(df: pl.DataFrame) -> pl.DataFrame:
    """ERR_<stat> = actual − predicted for the model targets and the derived
    percentages (NaN where there is no prediction)."""
    new: dict[str, np.ndarray] = {}
    get = lambda c: new[c] if c in new else _f(df, c)  # noqa: E731
    with np.errstate(divide="ignore", invalid="ignore"):
        new["FG_PCT"] = np.where(get("FGA") > 0, get("FGM") / _nan_if_zero(get("FGA")), np.nan)
        new["FT_PCT"] = np.where(get("FTA") > 0, get("FTM") / _nan_if_zero(get("FTA")), np.nan)
        if "PRED_FG_PCT" not in df.columns:
            new["PRED_FG_PCT"] = get("PRED_FGM") / _nan_if_zero(get("PRED_FGA"))
        if "PRED_FT_PCT" not in df.columns:
            new["PRED_FT_PCT"] = get("PRED_FTM") / _nan_if_zero(get("PRED_FTA"))
        for stat in ERR_TARGETS + ["FG_PCT", "FT_PCT"]:
            has_pred = f"PRED_{stat}" in df.columns or f"PRED_{stat}" in new
            pred = get(f"PRED_{stat}") if has_pred else np.nan
            new[f"ERR_{stat}"] = get(stat) - pred
    df = _with(df, new)
    df = add_efficiency(df)
    eff: dict[str, np.ndarray] = {}
    for name, (made, att, p) in EFFICIENCY.items():
        eff[f"PRED_{name}"] = _f(df, f"PRED_{made}") - p * _f(df, f"PRED_{att}")
        eff[f"ERR_{name}"] = _f(df, name) - eff[f"PRED_{name}"]
    return _with(df, eff)
