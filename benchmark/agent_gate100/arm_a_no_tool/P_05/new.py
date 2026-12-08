import pandas as pd
import numpy as np


def f(df):
    conditions = [
        df['score'] >= 90,
        (df['score'] >= 70) & (df['age'] < 30),
        df['score'] >= 70,
    ]
    choices = ['A', 'B', 'C']
    out = df.copy()
    out['label'] = np.select(conditions, choices, default='D')
    return out
