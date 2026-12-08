import pandas as pd
import numpy as np


def f(df):
    # groupby drops NaN keys, so do the same before picking the max row per group
    d = df[df['g'].notna()]
    out = d.sort_values(['g', 'v'], ascending=[True, False])
    return out.drop_duplicates(subset='g', keep='first').reset_index(drop=True)
