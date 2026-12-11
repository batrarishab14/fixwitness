from __future__ import annotations
import pandas as pd

LEAGUE_FG_PCT = 0.471

LEAGUE_FT_PCT = 0.783

EFFICIENCY = {"EFF_FG": ("FGM", "FGA", LEAGUE_FG_PCT), "EFF_FT": ("FTM", "FTA", LEAGUE_FT_PCT)}

def add_efficiency(df: pd.DataFrame) -> pd.DataFrame:
    """EFF_FG / EFF_FT (makes above the league rate on the same attempts) on a
    box-score frame; returned as is when it already carries them."""
    if all(name in df.columns for name in EFFICIENCY):
        return df
    df = df.reset_index(drop=True)
    for name, (made, att, p) in EFFICIENCY.items():
        df[name] = df[made].astype(float) - p * df[att].astype(float)
    return df
