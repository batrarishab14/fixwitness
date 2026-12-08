import pandas as pd
import numpy as np

def f(df):
    out = df.copy()
    out.loc[out['b'] > 0, 'a'] = 0.0
    out['flag'] = 0
    out.loc[out['a'].isna(), 'flag'] = 1
    return out
