"""Battery function pd_groupby_cummin (pandas). Written before any run; not tuned."""
import pandas as pd

SCHEMA = {"k": "str", "x": "float", "y": "int", "s": "str"}


def f(df):
    return df.assign(c=df.groupby("k")["x"].cummin())[["k", "c"]]
