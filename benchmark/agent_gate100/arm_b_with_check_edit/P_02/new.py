import pandas as pd
import numpy as np

def f(df):
    out = df.copy()
    factor = np.where(df['region'] == 'EU', 1.2, 1.0)
    out['total'] = df['price'] * df['qty'] * factor
    return out
