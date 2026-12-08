import pandas as pd
import numpy as np


def f(df):
    out = df.copy()
    total = df.groupby('grp')['val'].transform('sum')
    share = df['val'] / total
    # rows with a null group key get 0.0, as in the original loop
    out['share'] = share.where(df['grp'].notna(), 0.0)
    return out
