import pandas as pd
import numpy as np


def f(df):
    out = df.copy()
    # text before the first '-' (whole string if none), same as split('-')[0];
    # (?s) so the match also spans newlines
    out['prefix'] = out['code'].str.replace(r'(?s)-.*', '', regex=True)
    out['n'] = out['code'].str.len()
    return out
