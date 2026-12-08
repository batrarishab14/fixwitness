import pandas as pd
import numpy as np

def f(df):
    out = df.copy()
    score = out['score']
    out['tier'] = np.select(
        [score.isna(), (score >= 0.8) & (out['region'] == 'EU'), score >= 0.8],
        ['missing', 'high_eu', 'high'],
        default='low',
    )
    return out
