import pandas as pd
import numpy as np

def f(df):
    latest = {}
    for _, row in df.sort_values('updated', kind='mergesort').iterrows():
        latest[row['cust_id']] = row
    out = pd.DataFrame(list(latest.values()))
    return out.sort_values('cust_id').reset_index(drop=True)
