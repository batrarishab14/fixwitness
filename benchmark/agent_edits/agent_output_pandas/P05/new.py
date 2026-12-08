import pandas as pd


def f(df):
    means = (
        df.groupby("cust", as_index=False)["amount"]
        .mean()
        .rename(columns={"amount": "cust_avg"})
    )
    out = df.reset_index(drop=True).merge(
        means, on="cust", how="left", validate="many_to_one"
    )
    out.index = df.index
    return out
