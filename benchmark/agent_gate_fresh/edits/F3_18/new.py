import pandas as pd
import numpy as np

def f(df):
    out = df.sort_values(['ticker', 'date']).copy()
    ma = out.groupby('ticker')['close'].rolling(3, min_periods=1).mean()
    ma = ma.reset_index(level=0, drop=True)
    # np.mean propagated NaN from any missing value in the window; rolling().mean() skips it
    n_nan = out['close'].isna().astype(int).groupby(out['ticker']).rolling(3, min_periods=1).sum()
    n_nan = n_nan.reset_index(level=0, drop=True)
    out['ma3'] = ma.where(n_nan == 0)
    return out
