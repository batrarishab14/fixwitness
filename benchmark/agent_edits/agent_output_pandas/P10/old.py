import pandas as pd


def f(df):
    out = df.copy()
    out["flag"] = (out["amount"] > 0) & out["cust"].notna()
    return out
