import pandas as pd
import numpy as np

def f(df):
    out = df.copy()
    is_na = out['ts'].isna()
    weekend = out['ts'].dt.weekday >= 5
    out['day_type'] = np.where(is_na, 'unknown', np.where(weekend, 'weekend', 'weekday'))
    out['month'] = out['ts'].dt.month.where(~is_na)
    return out
