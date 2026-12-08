import pandas as pd
import numpy as np

def f(df):
    out = df.copy()
    out['band'] = np.where(out['age'] < 18, 'minor',
                  np.where(out['age'] < 65, 'adult', 'senior'))
    return out
