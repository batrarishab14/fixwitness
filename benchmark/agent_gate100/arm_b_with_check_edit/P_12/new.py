import pandas as pd
import numpy as np

def f(df):
    lookup = pd.DataFrame({'k': [1, 2, 3, 4], 'name': ['a', 'b', 'c', 'd']})
    out = df.merge(lookup, on='k', how='left')
    out.index = df.index
    return out
