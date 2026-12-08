import pandas as pd
import numpy as np

def f(df):
    out = df.sort_values(['ticker', 'date']).copy()
    out['ma3'] = np.nan
    for t, sub in out.groupby('ticker'):
        vals = sub['close'].to_numpy()
        ma = []
        for i in range(len(vals)):
            w = vals[max(0, i - 2): i + 1]
            ma.append(np.mean(w))
        out.loc[sub.index, 'ma3'] = ma
    return out
