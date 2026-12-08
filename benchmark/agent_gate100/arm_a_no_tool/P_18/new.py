import pandas as pd


def f(df):
    return df.groupby('g').agg(
        x_sum=('x', 'sum'),
        x_mean=('x', 'mean'),
        y_max=('y', 'max'),
    ).reset_index()
