import pandas as pd
import numpy as np

def f(df):
    d = [None]
    vals = df['v'].tolist()
    for i in range(1, len(vals)):
        d.append(vals[i] - vals[i - 1])
    out = df.copy()
    out['delta'] = d
    return out
