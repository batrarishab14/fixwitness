import pandas as pd
import numpy as np

def f(df):
    out = df.copy()
    out['v'] = out['v'].clip(lower=0)
    out['w'] = out['w'].clip(upper=100)
    return out
