import pandas as pd
import numpy as np

def f(df):
    is_str = df['name'].map(lambda s: isinstance(s, str))
    norm = df['name'].astype(object).str.strip().str.lower().str.replace(' ', '_', regex=False)
    out = df.copy()
    out['name'] = norm.where(is_str, df['name'])
    out['amount'] = df['amount'].round(2)
    out = out[is_str & (norm.str.len() > 0)]
    return out.reset_index(drop=True)
