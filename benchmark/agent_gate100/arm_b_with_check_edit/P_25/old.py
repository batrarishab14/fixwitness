import pandas as pd
import numpy as np

def f(df):
    out = df.copy()
    out['v'] = out.groupby('g')['v'].transform(lambda s: s.ffill())
    out['w'] = out.groupby('g')['v'].transform(lambda s: s.bfill())
    return out
