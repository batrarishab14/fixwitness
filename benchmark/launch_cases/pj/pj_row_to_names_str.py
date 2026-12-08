"""pyjanitor 0.31.0 public API call: janitor.row_to_names(df, 0)"""
import janitor, pandas as pd
SCHEMA = {"a":"str","b":"str"}

def f(df):
    return janitor.row_to_names(df, 0)
