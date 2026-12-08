import pandas as pd
import numpy as np

def f(df):
    res = []
    vals = df['v'].tolist()
    for i in range(len(vals)):
        w = vals[max(0, i - 2):i + 1]
        res.append(sum(w) / len(w) if len(w) == 3 else None)
    out = df.copy()
    out['ma3'] = res
    return out
