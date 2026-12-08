import pandas as pd
import numpy as np


def f(df):
    out = df.copy()
    out['v'] = out.groupby('g')['v'].ffill()
    # w is computed from the already forward-filled v, as in old.py
    out['w'] = out.groupby('g')['v'].bfill()
    return out
