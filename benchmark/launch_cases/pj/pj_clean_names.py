"""pyjanitor 0.31.0 public API call: janitor.clean_names(df)"""
import janitor, pandas as pd
SCHEMA = {"Name A":"str","b-c":"int","D":"float"}

def f(df):
    return janitor.clean_names(df)
