import pandas as pd
import numpy as np

def f(df):
    out = df.copy()
    kinds = []
    months = []
    for t in out['ts']:
        if pd.isna(t):
            kinds.append('unknown')
            months.append(None)
        else:
            kinds.append('weekend' if t.weekday() >= 5 else 'weekday')
            months.append(t.month)
    out['day_type'] = kinds
    out['month'] = months
    return out
