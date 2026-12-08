import pandas as pd
import numpy as np

def f(df):
    store = df.groupby('store')['sales']
    keep = (store.transform('size') >= 3) & (store.transform('sum') > 10)
    return df[keep].sort_index()
