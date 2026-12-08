import pandas as pd
import numpy as np


def f(df):
    out = df.copy()
    total = df['price'] * df['qty']
    out['total'] = np.where(df['region'] == 'EU', total * 1.2, total)
    return out
