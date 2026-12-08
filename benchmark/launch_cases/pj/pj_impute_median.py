"""pyjanitor 0.31.0 public API call: janitor.impute(df, 'a', statistic_column_name='median')"""
import janitor, pandas as pd
SCHEMA = {"a":"float","b":"float"}

def f(df):
    return janitor.impute(df, 'a', statistic_column_name='median')
