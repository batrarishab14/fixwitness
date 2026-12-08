import pandas as pd
import numpy as np

def f(df):
    out = df.copy()
    counts = df['cat'].value_counts()
    total = counts.sum()
    out['share'] = 0.0
    for k in counts.index:
        out.loc[out['cat'] == k, 'share'] = counts[k] / total
    return out
