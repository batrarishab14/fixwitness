"""pyjanitor 0.31.0 public API call: janitor.min_max_scale(df, column_name='a')"""
import janitor, pandas as pd
SCHEMA = {"a":"float","b":"float"}

def f(df):
    return janitor.min_max_scale(df, column_name='a')
