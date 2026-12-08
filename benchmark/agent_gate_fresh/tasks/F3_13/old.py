import pandas as pd
import numpy as np

def f(df):
    out = df.sort_values(['sensor', 'ts']).reset_index(drop=True)
    last = {}
    prev = []
    for _, row in out.iterrows():
        prev.append(last.get(row['sensor'], np.nan))
        last[row['sensor']] = row['reading']
    out['prev_reading'] = prev
    out['delta'] = out['reading'] - out['prev_reading']
    return out
