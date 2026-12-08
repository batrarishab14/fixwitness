"""pyjanitor 0.31.0 public API call: df.dropna(subset=['a'])[['a','b']].groupby('a').size().reset_index()"""
import janitor, pandas as pd
SCHEMA = {"a":"str","b":"int"}

def f(df):
    return df.dropna(subset=['a'])[['a','b']].groupby('a').size().reset_index()
