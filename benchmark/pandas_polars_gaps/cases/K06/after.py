from __future__ import annotations
import pandas as pd

SCHEMA = {"team_id": "int", "pts": "int"}

def f(cur: pd.DataFrame, prev: pd.DataFrame) -> pd.DataFrame:
    m = pd.merge(cur, prev, on='team_id', suffixes=('_c', '_p'))
    out = m[['team_id']].copy()
    out['delta'] = m['pts_c'].sub(m['pts_p'])
    return out
