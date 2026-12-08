import pandas as pd


def f(df):
    out = df.copy()
    out["amount"] = out["amount"].fillna(0)
    out = out[out["amount"] != 0]
    return out
