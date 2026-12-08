import pandas as pd
import numpy as np

def f(df):
    lookup = pd.DataFrame({'k': [1, 2, 3, 4], 'name': ['a', 'b', 'c', 'd']})
    names = []
    for k in df['k']:
        hit = lookup.loc[lookup['k'] == k, 'name']
        names.append(hit.iloc[0] if len(hit) else None)
    out = df.copy()
    out['name'] = names
    return out
