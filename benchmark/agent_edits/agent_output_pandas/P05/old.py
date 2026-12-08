import pandas as pd


def f(df):
    m = df.groupby("cust")["amount"].mean()
    out = df.copy()
    out["cust_avg"] = out["cust"].map(m)
    return out
