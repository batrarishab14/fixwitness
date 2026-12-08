import pandas as pd
import numpy as np

def f(df):
    return (
        df.loc[lambda d: d['sku'].isin(d['sku'].value_counts().loc[lambda s: s >= 2].index)]
        .loc[lambda d: d['qty'] > 0]
        .sort_values(['sku', 'qty'], ascending=[True, False])
        .reset_index(drop=True)
    )
