import pandas as pd


def f(df):
    lookup = pd.DataFrame({'k': [1, 2, 3, 4], 'name': ['a', 'b', 'c', 'd']})
    base = df.drop(columns=['name'], errors='ignore')
    out = base.merge(lookup, on='k', how='left')
    out.index = df.index
    return out
