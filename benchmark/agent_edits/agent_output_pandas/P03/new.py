import pandas as pd


def f(df):
    return df[df["amount"] > 0]
