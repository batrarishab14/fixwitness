import pandas as pd
import numpy as np

def f(df):
    conditions = [
        df['score'] >= 90,
        (df['score'] >= 70) & (df['age'] < 30),
        df['score'] >= 70,
    ]
    out = df.copy()
    out['label'] = np.select(conditions, ['A', 'B', 'C'], default='D')
    return out
