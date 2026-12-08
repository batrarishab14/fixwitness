import pandas as pd


def f(df):
    out = df.copy()
    out["share"] = out["amount"] / out["amount"].sum()
    return out
