import pandas as pd


def f(df):
    # drop_duplicates("cust") is not equivalent here: first() takes the first
    # non-null value per column and drops rows whose cust is NaN, so the
    # groupby is kept to preserve results.
    return df.groupby("cust", as_index=False).first()
