import pandas as pd
import numpy as np

def f(df):
    return df.groupby('g').agg(tot=('x', 'sum'), avg_w=('w', 'mean'), n=('x', 'size')).reset_index()
