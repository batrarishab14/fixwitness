"""pyjanitor 0.31.0 public API call: janitor.count_cumulative_unique(df, 'a', 'cum', case_sensitive=False)"""
import janitor, pandas as pd
SCHEMA = {"a":"str","b":"int"}

def f(df):
    return janitor.count_cumulative_unique(df, 'a', 'cum', case_sensitive=False)
