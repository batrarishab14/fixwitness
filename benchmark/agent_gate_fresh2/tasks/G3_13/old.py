import pandas as pd
import numpy as np

def f(df):
    out = df.groupby('hour').aggregate(np.median)
    return out.reset_index()
