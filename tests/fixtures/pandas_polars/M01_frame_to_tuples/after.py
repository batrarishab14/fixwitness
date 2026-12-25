from __future__ import annotations
import math
from datetime import date, datetime, timedelta
import polars as pl

def _is_missing(v) -> bool:
    return v is None or (isinstance(v, float) and math.isnan(v))

def _frame_to_tuples(df: pl.DataFrame, cols: list[str]) -> list[tuple]:
    out = []
    for row in df.select(cols).iter_rows():
        vals = []
        for col, v in zip(cols, row):
            if col in ("PLAYER_ID", "TEAM_ID"):
                vals.append(int(v))
            elif col == "GAME_DATE":
                vals.append(v if not isinstance(v, datetime) else v.date())
            elif col in ("GAME_ID", "SEASON", "PLAYER_NAME", "TEAM_NAME", "MATCHUP", "POSITION"):
                vals.append("" if _is_missing(v) else str(v))
            else:
                vals.append(float(v))
        out.append(tuple(vals))
    return out
