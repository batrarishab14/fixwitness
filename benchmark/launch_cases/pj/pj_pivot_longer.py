"""pyjanitor 0.31.0 public API call: janitor.pivot_longer(df, index='id')"""
import janitor, pandas as pd
SCHEMA = {"id":"int","x":"float","y":"float"}

def f(df):
    return janitor.pivot_longer(df, index='id')
