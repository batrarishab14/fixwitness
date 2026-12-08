import pandas as pd
import numpy as np

def f(df):
    out = df.copy()
    neg = out['delta'] < 0
    nonneg_mean = out['delta'].where(~neg).groupby(out['team']).transform('mean')
    mask = neg & out['team'].notna()
    out.loc[mask, 'delta'] = nonneg_mean[mask]
    return out
