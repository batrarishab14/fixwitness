import pandas as pd
import numpy as np

def f(df):
    out = df.copy()
    # cast back to the column's dtype so 'prefix' keeps the string dtype apply() gave
    out['prefix'] = out['code'].str.split('-').str[0].astype(out['code'].dtype)
    out['n'] = out['code'].str.len()
    return out
