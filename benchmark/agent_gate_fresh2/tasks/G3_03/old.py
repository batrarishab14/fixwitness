import pandas as pd
import numpy as np

def f(df):
    def _norm(g):
        g = g.copy()
        g['val'] = g['val'] / g['val'].max()
        return g
    return df.groupby('grp', group_keys=False).apply(_norm)
