import pandas as pd
import numpy as np

def f(df):
    return df.groupby('g').agg(users=('u', 'nunique'), total=('x', 'sum')).reset_index()
