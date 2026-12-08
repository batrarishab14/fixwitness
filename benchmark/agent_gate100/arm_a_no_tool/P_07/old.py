import pandas as pd
import numpy as np

def f(df):
    return df[(df['a'] > 3) & (df['b'] == 'x') | (df['c'] < 0.5)]
