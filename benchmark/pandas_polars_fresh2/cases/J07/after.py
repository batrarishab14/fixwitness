from __future__ import annotations
import pandas as pd

SEASON_FULL_GAMES = 20

def season_factor(df: pd.DataFrame) -> pd.Series:
    """min(SEASON_GAMES, SEASON_FULL_GAMES) / SEASON_FULL_GAMES per row: how much
    of its weight the season window gets (1 where the count is unknown)."""
    if "SEASON_GAMES" not in df.columns:
        return pd.Series(1.0, index=df.index)
    return (df["SEASON_GAMES"].astype(float).clip(lower=0, upper=SEASON_FULL_GAMES) / SEASON_FULL_GAMES).where(lambda s: s.notna(), 1.0)
