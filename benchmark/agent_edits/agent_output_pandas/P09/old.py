import pandas as pd


def f(df):
    return df.nlargest(3, "amount")
