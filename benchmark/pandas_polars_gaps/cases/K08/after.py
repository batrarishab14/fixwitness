from __future__ import annotations
import pandas as pd

SCHEMA = {"team_id": "int", "pts": "int"}

def f(df: pd.DataFrame) -> pd.DataFrame:
    return df.groupby('team_id', as_index=False).agg(pts=('pts', 'sum'))
