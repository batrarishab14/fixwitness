import pandas as pd
import numpy as np

def f(df):
    out = df.copy()
    for g in out['team'].dropna().unique():
        idx = out.index[out['team'] == g]
        vals = out.loc[idx, 'delta']
        neg = vals < 0
        if neg.any():
            out.loc[idx[neg.to_numpy()], 'delta'] = vals[~neg].mean()
    return out
