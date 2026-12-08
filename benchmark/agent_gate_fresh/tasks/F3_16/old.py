import pandas as pd
import numpy as np

def f(df):
    top = list(df['city'].value_counts().index[:3])
    labels = []
    for c in df['city']:
        if pd.isna(c):
            labels.append(None)
        elif c in top:
            labels.append(c)
        else:
            labels.append('other')
    out = df.copy()
    out['city_group'] = labels
    return out
