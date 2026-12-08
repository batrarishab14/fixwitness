import pandas as pd
import numpy as np

def f(df):
    out = df.copy()
    share = df['val'] / df.groupby('grp')['val'].transform('sum')
    # rows with a missing group key were never matched in old.py and stay 0.0
    out['share'] = share.where(df['grp'].notna(), 0.0)
    return out
