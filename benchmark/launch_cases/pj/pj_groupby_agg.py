"""pyjanitor 0.31.0 public API call: janitor.groupby_agg(df, by='k', new_column_name='m', agg_column_name='x', agg='mean')"""
import janitor, pandas as pd
SCHEMA = {"k":"str","x":"float"}

def f(df):
    return janitor.groupby_agg(df, by='k', new_column_name='m', agg_column_name='x', agg='mean')
