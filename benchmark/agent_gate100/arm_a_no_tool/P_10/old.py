import pandas as pd
import numpy as np

def f(df):
    out = df.copy()
    out['prefix'] = out['code'].apply(lambda s: s.split('-')[0])
    out['n'] = out['code'].apply(lambda s: len(s))
    return out
