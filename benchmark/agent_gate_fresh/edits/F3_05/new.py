import pandas as pd
import numpy as np

def f(df):
    out = df.copy()
    out['label'] = (out['city'].map(str) + '-' + out['zip'].map(str)).str.upper()
    return out
