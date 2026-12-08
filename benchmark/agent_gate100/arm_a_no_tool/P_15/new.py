import pandas as pd


def f(df):
    return df['cat'].value_counts().rename_axis('cat').reset_index(name='n')
