import pandas as pd
import numpy as np

def f(df):
    out = df.copy()
    out['clean'] = out['name'].str.strip().str.lower().str.replace('  ', ' ', regex=False)
    return out
