from __future__ import annotations
import pandas as pd

SCHEMA = {"team_id": "int", "pts": "int"}

def f(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out['pts'] = out['pts'].fillna(-1)
    return out
