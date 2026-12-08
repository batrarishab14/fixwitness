import pandas as pd
import numpy as np

def f(df):
    out = df.copy()
    out['band'] = pd.cut(
        out['age'].fillna(65),
        bins=[-np.inf, 18, 65, np.inf],
        labels=['minor', 'adult', 'senior'],
        right=False,
    ).astype(object)
    return out
