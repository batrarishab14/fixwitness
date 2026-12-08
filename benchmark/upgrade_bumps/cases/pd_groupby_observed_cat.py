"""Battery function pd_groupby_observed_cat (pandas). Written before any run; not tuned."""
import pandas as pd

SCHEMA = {"k": "str", "x": "float", "y": "int", "s": "str"}


def f(df):
    return df.assign(k=df.k.astype("category")).groupby("k", observed=False)["x"].min()
