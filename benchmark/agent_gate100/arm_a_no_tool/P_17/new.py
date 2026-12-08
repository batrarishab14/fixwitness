import pandas as pd


def f(df):
    out = df.copy()
    out['name'] = out['code'].replace({'a': 'Alpha', 'b': 'Beta'})
    return out
