"""pyjanitor 0.31.0 public API call: df.groupby('a', dropna=False)['c'].sum().reset_index()"""
import janitor, pandas as pd
SCHEMA = {"a":"str","b":"int","c":"float"}

def f(df):
    return df.groupby('a', dropna=False)['c'].sum().reset_index()
