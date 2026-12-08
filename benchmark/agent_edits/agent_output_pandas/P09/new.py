import pandas as pd


def f(df):
    return (
        df.dropna(subset=["amount"])
        .sort_values("amount", ascending=False, kind="stable")
        .head(3)
    )
