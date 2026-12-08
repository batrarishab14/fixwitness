import pandas as pd
import numpy as np

def f(df):
    return df[df['a'] % 2 == 0].reset_index(drop=True)
