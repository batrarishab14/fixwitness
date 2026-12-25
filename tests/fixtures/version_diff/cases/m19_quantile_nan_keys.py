"""M19 / pandas #33200: groupby().quantile() with NaN group keys. Code never changes; the library does."""
import pandas as pd

SCHEMA = {"cust": "str", "amount": "float"}


def f(df):
    return df.groupby("cust")["amount"].quantile(0.5)
