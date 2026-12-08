import pandas as pd


def f(df):
    return df["amount"].groupby(df["cust"]).sum()
