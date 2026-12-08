import pandas as pd
import numpy as np

def f(df):
    r = df.groupby('g').agg({'x': ['sum', 'mean'], 'y': 'max'})
    r.columns = ['_'.join(c) for c in r.columns]
    return r.reset_index()
