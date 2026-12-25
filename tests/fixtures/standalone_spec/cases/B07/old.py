import pandas as pd
def f(df):
    return df.groupby('k', dropna=False)['v'].sum().reset_index()
