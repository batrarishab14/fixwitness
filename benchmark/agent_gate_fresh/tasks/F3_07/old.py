import pandas as pd
import numpy as np

def f(df):
    parts = []
    for q in ['q1', 'q2', 'q3']:
        tmp = df[['store', q]].rename(columns={q: 'sales'})
        tmp['quarter'] = q
        parts.append(tmp)
    out = pd.concat(parts, ignore_index=True)
    return out[['store', 'quarter', 'sales']]
