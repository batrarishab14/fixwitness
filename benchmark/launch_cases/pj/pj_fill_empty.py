"""pyjanitor 0.31.0 public API call: janitor.fill_empty(df, column_names=['a'], value='x')"""
import janitor, pandas as pd
SCHEMA = {"a":"str","b":"float"}

def f(df):
    return janitor.fill_empty(df, column_names=['a'], value='x')
