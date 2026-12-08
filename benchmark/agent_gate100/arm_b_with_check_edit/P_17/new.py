import pandas as pd
import numpy as np

def f(df):
    out = df.copy()
    out['name'] = out['code'].replace({'a': 'Alpha', 'b': 'Beta'})
    return out
