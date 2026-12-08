"""Battery function pd_groupby_sum (pandas). Written before any run; not tuned."""
import pandas as pd

SCHEMA = {"k": "str", "x": "float", "y": "int", "s": "str"}


def f(df):
    return df.groupby("k", as_index=False)["x"].sum()
