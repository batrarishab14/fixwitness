import pandas as pd
import numpy as np

def f(df):
    out = df.copy()
    out.loc[out['v'] < 0, 'v'] = 0
    out.loc[out['w'] > 100, 'w'] = 100
    return out
