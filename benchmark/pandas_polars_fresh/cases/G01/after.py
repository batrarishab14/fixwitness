from __future__ import annotations
from datetime import date, datetime, timedelta
import pandas as pd

STALE_PLAYER_YEARS = 2

def drop_stale_players(players: pd.DataFrame, as_of: date) -> pd.DataFrame:
    """Remove all rows of players whose newest game is >= STALE_PLAYER_YEARS old."""
    cutoff = pd.Timestamp(as_of) - pd.DateOffset(years=STALE_PLAYER_YEARS)
    last = players.groupby("PLAYER_ID")["GAME_DATE"].transform("max")
    return players.loc[last.gt(cutoff)].reset_index(drop=True)
