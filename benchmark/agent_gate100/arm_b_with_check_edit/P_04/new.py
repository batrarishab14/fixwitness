import pandas as pd
import numpy as np

def f(df):
    out = df.copy()
    filled = df['x'].fillna(df.groupby('grp')['x'].transform('mean'))
    # rows with a missing group key were dropped by the old groupby-apply and become NaN
    out['x'] = filled.where(df['grp'].notna())
    return out
