import pandas as pd
import numpy as np


def f(df):
    out = df.copy()
    out['d'] = pd.to_datetime(out['s'], format='mixed', errors='coerce')
    return out
