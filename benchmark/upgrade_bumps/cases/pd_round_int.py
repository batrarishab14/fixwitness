"""Battery function pd_round_int (pandas). Written before any run; not tuned."""
import pandas as pd

SCHEMA = {"k": "str", "x": "float", "y": "int", "s": "str"}


def f(df):
    return df.assign(r=df.x.round(0).astype("Int64"))[["r"]]
