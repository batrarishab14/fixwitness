import pandas as pd
import numpy as np

def f(df):
    out = df[df['station'].notna()].copy()
    out['temp'] = out['temp'].fillna(out.groupby('station')['temp'].transform('mean'))
    return out.sort_index()
