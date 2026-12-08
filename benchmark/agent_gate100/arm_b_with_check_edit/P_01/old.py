import pandas as pd
import numpy as np

def f(df):
    out = df.copy()
    out['share'] = 0.0
    for k in df['grp'].unique():
        m = df['grp'] == k
        out.loc[m, 'share'] = df.loc[m, 'val'] / df.loc[m, 'val'].sum()
    return out
