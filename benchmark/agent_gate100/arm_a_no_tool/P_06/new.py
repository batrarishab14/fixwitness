import pandas as pd
import numpy as np


def f(df):
    out = df.copy()
    # single .loc assignments instead of chained indexing (pandas 3 / Copy-on-Write)
    out.loc[out['b'] > 0, 'a'] = 0.0
    out['flag'] = 0
    out.loc[out['a'].isna(), 'flag'] = 1
    return out
