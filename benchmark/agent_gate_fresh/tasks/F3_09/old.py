import pandas as pd
import numpy as np

def f(df):
    parts = []
    for station, g in df.groupby('station'):
        g = g.sort_values('ts').copy()
        g['temp'] = g['temp'].fillna(g['temp'].mean())
        parts.append(g)
    return pd.concat(parts).sort_index()
