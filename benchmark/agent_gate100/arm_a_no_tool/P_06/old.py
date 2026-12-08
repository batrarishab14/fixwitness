import pandas as pd
import numpy as np

def f(df):
    out = df.copy()
    out['a'][out['b'] > 0] = 0.0
    out['flag'] = 0
    out['flag'][out['a'].isna()] = 1
    return out
