import pandas as pd
import numpy as np

def f(df):
    out = df.copy()
    labels = []
    for _, row in out.iterrows():
        if pd.isna(row['score']):
            labels.append('missing')
        elif row['score'] >= 0.8 and row['region'] == 'EU':
            labels.append('high_eu')
        elif row['score'] >= 0.8:
            labels.append('high')
        else:
            labels.append('low')
    out['tier'] = labels
    return out
