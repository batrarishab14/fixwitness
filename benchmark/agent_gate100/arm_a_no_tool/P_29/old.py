import pandas as pd
import numpy as np

def f(df):
    def p(x):
        try:
            return pd.to_datetime(x)
        except Exception:
            return pd.NaT
    out = df.copy()
    out['d'] = out['s'].apply(p)
    return out
