import pandas as pd
import numpy as np

def f(df):
    out = df.copy()
    run = out.groupby('acct', dropna=False)['amt'].cumsum()
    # the loop version poisons an account's running total from its first NaN amount onward
    poisoned = out['amt'].isna().astype(int).groupby(out['acct'], dropna=False).cummax().astype(bool)
    out['running'] = run.mask(poisoned)
    return out
