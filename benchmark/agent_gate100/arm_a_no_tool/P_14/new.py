import pandas as pd


def f(df):
    out = df.copy()
    out['rk'] = df.groupby('grp')['score'].rank(method='first', ascending=False, na_option='bottom').astype('int64').to_numpy()
    return out
