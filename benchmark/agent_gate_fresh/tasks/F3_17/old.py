import pandas as pd
import numpy as np

def f(df):
    rows = []
    for r in sorted(df['region'].dropna().unique()):
        row = {'region': r}
        for p in sorted(df['product'].dropna().unique()):
            m = (df['region'] == r) & (df['product'] == p)
            row[p] = df.loc[m, 'units'].sum()
        rows.append(row)
    return pd.DataFrame(rows)
