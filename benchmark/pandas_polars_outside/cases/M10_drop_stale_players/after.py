from __future__ import annotations
from datetime import date, datetime, timedelta
import polars as pl

STALE_PLAYER_YEARS = 2

def _years_before(d: date, years: int) -> date:
    """d minus whole years (Feb 29 -> Feb 28), like pandas' DateOffset(years=...)."""
    try:
        return d.replace(year=d.year - years)
    except ValueError:
        return d.replace(year=d.year - years, day=28)

def drop_stale_players(players: pl.DataFrame, as_of: date) -> pl.DataFrame:
    """Remove all rows of players whose newest game is >= STALE_PLAYER_YEARS old."""
    cutoff = _years_before(as_of, STALE_PLAYER_YEARS)
    return players.filter(pl.col("GAME_DATE").max().over("PLAYER_ID") > cutoff)
