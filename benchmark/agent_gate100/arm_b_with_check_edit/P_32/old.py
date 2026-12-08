import pandas as pd
import numpy as np

def f(df):
    return df.groupby('k').filter(lambda g: len(g) > 1)
