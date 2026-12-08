import pandas as pd


def f(df):
    return df[df["amount"].fillna(0) != 0]
