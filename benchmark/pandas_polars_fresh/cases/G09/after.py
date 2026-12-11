from __future__ import annotations
import numpy as np
import pandas as pd

SEASON_FULL_GAMES = 20
SCHEMA = {"NORM_a": "float", "NORM_b": "float", "SEASON_GAMES": "int"}
FIXWITNESS_ARGS = {"col_weights": {"a": 1.0, "b": 2.0}}


def weighted_metric(df: pd.DataFrame, col_weights: dict[str, float], prefix: str = "NORM_") -> pd.Series:
    """Sum(w · NORM_col) / Sum(|w|); NaN components contribute 0, rows where
    every weighted component is NaN stay NaN. Season-window columns are scaled
    per row by season_factor (their weight grows with the games behind them).
    ``prefix`` picks the scale: NORM_ (standardized) or RARE_ (rarity)."""
    factor = season_factor(df)
    total = sum(abs(w) for w in col_weights.values() if w)
    if total == 0:
        return pd.Series(np.nan, index=df.index)
    acc = pd.Series(0.0, index=df.index)
    any_valid = pd.Series(False, index=df.index)
    for col, w in col_weights.items():
        norm_col = f"{prefix}{col}"
        if not w or norm_col not in df.columns:
            continue
        weight = w * factor if "_SEASON_" in col else w
        acc = acc.add(df[norm_col].fillna(0.0) * weight)
        any_valid = any_valid | df[norm_col].notna()
    return (acc / total).where(any_valid)

def season_factor(df: pd.DataFrame) -> pd.Series:
    """min(SEASON_GAMES, SEASON_FULL_GAMES) / SEASON_FULL_GAMES per row: how much
    of its weight the season window gets (1 where the count is unknown)."""
    if "SEASON_GAMES" not in df.columns:
        return pd.Series(1.0, index=df.index)
    return (df["SEASON_GAMES"].astype(float).clip(lower=0, upper=SEASON_FULL_GAMES) / SEASON_FULL_GAMES).fillna(1.0)
