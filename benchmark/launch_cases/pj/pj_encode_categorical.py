"""pyjanitor 0.31.0 public API call: janitor.encode_categorical(df, 'a').assign(a=lambda d: d['a'].astype(object))"""
import janitor, pandas as pd
SCHEMA = {"a":"str","b":"int"}

def f(df):
    return janitor.encode_categorical(df, 'a').assign(a=lambda d: d['a'].astype(object))
