"""pyjanitor 0.31.0 public API call: janitor.coalesce(df, 'a','b', target_column_name='c')"""
import janitor, pandas as pd
SCHEMA = {"a":"float","b":"float"}

def f(df):
    return janitor.coalesce(df, 'a','b', target_column_name='c')
