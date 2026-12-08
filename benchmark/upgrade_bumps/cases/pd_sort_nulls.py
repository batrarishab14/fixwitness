"""Battery function pd_sort_nulls (pandas). Written before any run; not tuned."""
import pandas as pd

SCHEMA = {"k": "str", "x": "float", "y": "int", "s": "str"}


def f(df):
    return df.sort_values("x", na_position="first")
