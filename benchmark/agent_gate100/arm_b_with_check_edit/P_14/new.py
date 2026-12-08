import pandas as pd
import numpy as np

def f(df):
    out = df.sort_values(['grp', 'score'], ascending=[True, False]).copy()
    out['rk'] = df.groupby('grp')['score'].rank(method='first', ascending=False, na_option='bottom')
    return out
