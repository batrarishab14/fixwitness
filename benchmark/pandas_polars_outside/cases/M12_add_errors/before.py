from __future__ import annotations
import numpy as np
import pandas as pd

LEAGUE_FG_PCT = 0.471

LEAGUE_FT_PCT = 0.783

EFFICIENCY = {"EFF_FG": ("FGM", "FGA", LEAGUE_FG_PCT), "EFF_FT": ("FTM", "FTA", LEAGUE_FT_PCT)}

ERR_TARGETS = ["PTS", "REB", "AST", "FG3M", "STL", "BLK", "FGM", "FGA", "FTM", "FTA"]

def add_efficiency(df: pd.DataFrame) -> pd.DataFrame:
    """EFF_FG / EFF_FT (makes above the league rate on the same attempts) on a
    box-score frame; returned as is when it already carries them."""
    if all(name in df.columns for name in EFFICIENCY):
        return df
    df = df.copy()
    for name, (made, att, p) in EFFICIENCY.items():
        df[name] = df[made].astype(float) - p * df[att].astype(float)
    return df

def add_errors(df: pd.DataFrame) -> pd.DataFrame:
    """ERR_<stat> = actual − predicted for the model targets and the derived
    percentages (NaN where there is no prediction)."""
    df = df.copy()
    df["FG_PCT"] = np.where(df["FGA"] > 0, df["FGM"] / df["FGA"].replace(0, np.nan), np.nan)
    df["FT_PCT"] = np.where(df["FTA"] > 0, df["FTM"] / df["FTA"].replace(0, np.nan), np.nan)
    if "PRED_FG_PCT" not in df.columns:
        df["PRED_FG_PCT"] = df["PRED_FGM"] / df["PRED_FGA"].replace(0, np.nan)
    if "PRED_FT_PCT" not in df.columns:
        df["PRED_FT_PCT"] = df["PRED_FTM"] / df["PRED_FTA"].replace(0, np.nan)
    for stat in ERR_TARGETS + ["FG_PCT", "FT_PCT"]:
        pred = df[f"PRED_{stat}"] if f"PRED_{stat}" in df.columns else np.nan
        df[f"ERR_{stat}"] = df[stat] - pred
    df = add_efficiency(df)
    for name, (made, att, p) in EFFICIENCY.items():
        df[f"PRED_{name}"] = df[f"PRED_{made}"] - p * df[f"PRED_{att}"]
        df[f"ERR_{name}"] = df[name] - df[f"PRED_{name}"]
    return df
