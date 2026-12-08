import pandas as pd
import numpy as np


def f(df):
    out = df.copy()
    band = pd.cut(
        out['age'],
        bins=[-np.inf, 18, 65, np.inf],
        labels=['minor', 'adult', 'senior'],
        right=False,
    )
    # old.py mapped NaN (and anything outside the bins) to 'senior'; kept for parity
    out['band'] = band.astype(object).fillna('senior').tolist()
    return out
