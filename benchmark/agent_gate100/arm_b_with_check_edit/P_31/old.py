import pandas as pd
import numpy as np

def f(df):
    return df.groupby('g').apply(lambda d: pd.Series({'tot': d['x'].sum(), 'avg_w': d['w'].mean(), 'n': len(d)})).reset_index()
