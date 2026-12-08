import pandas as pd


def f(df):
    return df.groupby("cust")["amount"].sum()
