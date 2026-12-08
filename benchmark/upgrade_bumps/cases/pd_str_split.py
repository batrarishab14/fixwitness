"""Battery function pd_str_split (pandas). Written before any run; not tuned."""
import pandas as pd

SCHEMA = {"k": "str", "x": "float", "y": "int", "s": "str"}


def f(df):
    return df.assign(p=df.s.str.split("-").str[0])[["p"]]
