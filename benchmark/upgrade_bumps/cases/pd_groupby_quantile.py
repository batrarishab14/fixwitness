"""Battery function pd_groupby_quantile (pandas). Written before any run; not tuned."""
import pandas as pd

SCHEMA = {"k": "str", "x": "float", "y": "int", "s": "str"}


def f(df):
    return df.groupby("k")["x"].quantile(0.5)
