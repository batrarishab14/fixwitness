"""Battery function pd_int_division (pandas). Written before any run; not tuned."""
import pandas as pd

SCHEMA = {"k": "str", "x": "float", "y": "int", "s": "str"}


def f(df):
    return df.assign(q=df.y / 2, r=df.y // 3)[["q", "r"]]
