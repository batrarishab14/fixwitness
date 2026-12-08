import pandas as pd
import numpy as np

def f(df):
    out = df.sort_values(['acct', 'day']).copy()
    out['running'] = 0.0
    prev = None
    total = 0.0
    for i, row in out.iterrows():
        if row['acct'] != prev:
            total = 0.0
            prev = row['acct']
        total += row['delta']
        out.at[i, 'running'] = total
    return out.reset_index(drop=True)
