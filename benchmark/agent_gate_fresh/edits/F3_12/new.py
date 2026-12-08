import pandas as pd
import numpy as np

def f(df):
    out = df.sort_values(['acct', 'day']).copy()
    # skipna=False keeps NaN propagating within an account, as the loop did
    out['running'] = out.groupby('acct')['delta'].transform(lambda s: s.cumsum(skipna=False))
    # rows with a missing account were reset on every row in the loop
    missing = out['acct'].isna()
    out.loc[missing, 'running'] = out.loc[missing, 'delta']
    return out.reset_index(drop=True)
