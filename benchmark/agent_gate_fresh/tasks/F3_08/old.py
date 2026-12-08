import pandas as pd
import numpy as np

def f(df):
    out = df.copy()
    out['rank_in_team'] = 0
    for team in df['team'].dropna().unique():
        sub = df[df['team'] == team].sort_values('points', ascending=False)
        for i, idx in enumerate(sub.index, start=1):
            out.loc[idx, 'rank_in_team'] = i
    return out
