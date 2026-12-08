import pandas as pd
import numpy as np

def f(df):
    m = df['name'].str.contains('^ab', regex=True, na=False) | df['name'].str.startswith('cd', na=False)
    return df[m == True]
