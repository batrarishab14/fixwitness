import pandas as pd


def f(df):
    return df[df['city'].isin(['Paris', 'Rome', 'Oslo'])]
