import pandas as pd
import numpy as np

def f(df):
    m = {'a': 'Alpha', 'b': 'Beta'}
    out = df.copy()
    out['name'] = out['code'].map(m)
    out['name'] = out['name'].fillna(out['code'])
    return out
