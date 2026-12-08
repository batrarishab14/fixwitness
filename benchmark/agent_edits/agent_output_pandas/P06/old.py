import pandas as pd


def f(df):
    return df.groupby("cust", as_index=False).first()
