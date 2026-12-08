import pandas as pd
import numpy as np

def f(df):
    out = df.copy()
    out['clean'] = out['name'].apply(lambda s: s.strip().lower().replace('  ', ' '))
    return out
