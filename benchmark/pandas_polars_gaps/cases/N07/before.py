from __future__ import annotations
import pandas as pd

SCHEMA = {"team_id": "int", "pts": "int"}

def f(cur: pd.DataFrame, prev: pd.DataFrame) -> pd.DataFrame:
    m = cur.merge(prev, on='team_id', how='inner', suffixes=('_c', '_p'))
    return pd.DataFrame({'team_id': m['team_id'], 'delta': m['pts_c'] - m['pts_p']})
