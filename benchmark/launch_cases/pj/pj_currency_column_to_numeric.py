"""pyjanitor 0.31.0 public API call: janitor.currency_column_to_numeric(df, 'a')"""
import janitor, pandas as pd
SCHEMA = {"a":"str"}

def f(df):
    return janitor.currency_column_to_numeric(df, 'a')
