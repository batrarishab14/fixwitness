import pandas as pd


def f(df):
    return df.assign(share=df["amount"] / df["amount"].sum())
