import pandas as pd
import numpy as np

def f(df):
    parts = []
    for c in ['q1', 'q2', 'q3']:
        p = df[['id', c]].rename(columns={c: 'value'})
        p['quarter'] = c
        parts.append(p)
    return pd.concat(parts, ignore_index=True)
