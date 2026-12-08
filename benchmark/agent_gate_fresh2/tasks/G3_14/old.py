import pandas as pd
import numpy as np

def f(df):
    order = df['x'].argsort()
    d = df.iloc[order.values].copy()
    d['ecdf'] = d['w'].cumsum()
    d['ecdf'] = d['ecdf'] / d['ecdf'].max()
    return d.reset_index(drop=True)
