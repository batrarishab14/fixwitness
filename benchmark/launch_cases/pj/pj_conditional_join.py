"""pyjanitor 0.31.0 public API call: janitor.conditional_join(df, df.rename(columns={'a':'a2','b':'b2'}), ('a','a2','<'), ('b','b2','>='))"""
import janitor, pandas as pd
SCHEMA = {"a":"int","b":"int"}

def f(df):
    return janitor.conditional_join(df, df.rename(columns={'a':'a2','b':'b2'}), ('a','a2','<'), ('b','b2','>='))
