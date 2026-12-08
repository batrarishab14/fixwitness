import pandas as pd


def f(df):
    out = df.copy()
    out['month'] = out['ts'].dt.strftime('%Y-%m')
    return out.groupby('month')['v'].sum().reset_index()
