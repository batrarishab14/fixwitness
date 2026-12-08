import pandas as pd
import numpy as np

def f(df):
    out = df.copy()
    out['x'] = out.groupby('grp', group_keys=False)['x'].apply(lambda s: s.fillna(s.mean()))
    return out
