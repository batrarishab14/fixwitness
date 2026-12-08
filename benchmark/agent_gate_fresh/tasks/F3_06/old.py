import pandas as pd
import numpy as np

def f(df):
    counts = df['sku'].value_counts()
    keep = counts[counts >= 2].index
    out = df[df['sku'].isin(keep)]
    out = out[out['qty'] > 0]
    out = out.sort_values(['sku', 'qty'], ascending=[True, False])
    out = out.reset_index(drop=True)
    return out
