import pandas as pd
import numpy as np

def f(df):
    totals = []
    for _, row in df.iterrows():
        t = row['price'] * row['qty']
        if row['region'] == 'EU':
            t = t * 1.2
        totals.append(t)
    out = df.copy()
    out['total'] = totals
    return out
