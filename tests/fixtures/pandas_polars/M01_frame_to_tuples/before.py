from __future__ import annotations
import pandas as pd

def _frame_to_tuples(df: pd.DataFrame, cols: list[str]) -> list[tuple]:
    out = []
    for row in df[cols].itertuples(index=False):
        vals = []
        for col, v in zip(cols, row):
            if col in ("PLAYER_ID", "TEAM_ID"):
                vals.append(int(v))
            elif col == "GAME_DATE":
                vals.append(pd.Timestamp(v).date())
            elif col in ("GAME_ID", "SEASON", "PLAYER_NAME", "TEAM_NAME", "MATCHUP", "POSITION"):
                vals.append("" if pd.isna(v) else str(v))
            else:
                vals.append(float(v))
        out.append(tuple(vals))
    return out
