import pandas as pd
import numpy as np


def f(df):
    out = df.copy()
    out['x'] = out['x'].fillna(out.groupby('grp')['x'].transform('mean'))
    return out
