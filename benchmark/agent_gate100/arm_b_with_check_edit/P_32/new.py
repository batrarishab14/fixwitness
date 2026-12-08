import pandas as pd
import numpy as np

def f(df):
    return df[df.duplicated('k', keep=False) & df['k'].notna()]
