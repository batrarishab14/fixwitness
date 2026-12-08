import pandas as pd
import numpy as np

def f(df):
    out = df.copy()
    out['pos'] = out.groupby('grp')['w'].transform(
        lambda w: w.shift(1).fillna(0).cumsum() + (w - w.sum()) / 2)
    return out
