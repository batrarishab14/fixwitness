"""pyjanitor 0.31.0 public API call: janitor.complete(df, 'a','b')"""
import janitor, pandas as pd
SCHEMA = {"a":"str","b":"int","c":"float"}

def f(df):
    return janitor.complete(df, 'a','b')
