import pandas as pd
import numpy as np

def f(df):
    df = df.copy()
    stacked = (df['y'] - df['baseline']).dropna().cumsum()
    offsets = stacked.shift(1).fillna(0)
    df['y'] = stacked
    df['baseline'] = df['baseline'] + offsets
    return df
