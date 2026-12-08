import pandas as pd
import numpy as np

def f(df):
    out = df.sort_values(['grp', 'score'], ascending=[True, False]).copy()
    out['rk'] = out.groupby('grp').cumcount() + 1
    return out
