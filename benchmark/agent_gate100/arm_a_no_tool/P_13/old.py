import pandas as pd
import numpy as np

def f(df):
    run = {}
    res = []
    for a, x in zip(df['acct'], df['amt']):
        run[a] = run.get(a, 0) + x
        res.append(run[a])
    out = df.copy()
    out['running'] = res
    return out
