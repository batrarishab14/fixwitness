import pandas as pd
import numpy as np

def f(df):
    keep = []
    for store, sub in df.groupby('store'):
        if len(sub) >= 3 and sub['sales'].sum() > 10:
            keep.append(sub)
    if not keep:
        return df.iloc[0:0].copy()
    return pd.concat(keep).sort_index()
