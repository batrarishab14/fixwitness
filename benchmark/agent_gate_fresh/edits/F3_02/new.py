import pandas as pd
import numpy as np

def f(df):
    out = df.copy()
    out['colour'] = out['colour'].fillna('none')
    out['colour_count'] = out['colour'].map(out['colour'].value_counts())
    out['share'] = out['colour_count'] / len(out)
    return out
