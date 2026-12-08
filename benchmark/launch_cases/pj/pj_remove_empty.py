"""pyjanitor 0.31.0 public API call: janitor.remove_empty(df)"""
import janitor, pandas as pd
SCHEMA = {"a":"float","b":"float","s":"str"}

def f(df):
    return janitor.remove_empty(df)
