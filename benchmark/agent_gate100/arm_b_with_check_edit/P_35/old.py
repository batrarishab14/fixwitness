import pandas as pd
import numpy as np

def f(df):
    return df.groupby('g').agg(users=('u', lambda s: len(set(s))), total=('x', 'sum')).reset_index()
