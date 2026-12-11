from __future__ import annotations
import polars as pl

def is_team_exists(team_id: int, totals_df: pl.DataFrame) -> bool:
    return team_id in set(totals_df['team_id'].to_list())
