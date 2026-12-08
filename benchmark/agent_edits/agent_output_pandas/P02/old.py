import pandas as pd


def f(df):
    out = df.copy()
    out["tier"] = out["amount"].apply(lambda a: "big" if a > 100 else "small")
    return out
