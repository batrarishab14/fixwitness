import pandas as pd
import numpy as np

def f(df):
    out = df.copy()
    out['month'] = out['ts'].apply(lambda d: d.strftime('%Y-%m'))
    return out.groupby('month')['v'].sum().reset_index()
