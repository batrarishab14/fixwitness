"""Battery function pd_merge_self (pandas). Written before any run; not tuned."""
import pandas as pd

SCHEMA = {"k": "str", "x": "float", "y": "int", "s": "str"}


def f(df):
    return df[["k", "x"]].merge(df.groupby("k", as_index=False)["x"].mean(), on="k", suffixes=("", "_m"))
