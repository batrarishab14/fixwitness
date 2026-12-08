import pandas as pd
import numpy as np

def f(df):
    out = df.copy()
    out['month'] = out['ts'].dt.strftime('%Y-%m')
    return out.groupby('month')['v'].sum().reset_index()
