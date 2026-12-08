"""Battery function pd_value_counts (pandas). Written before any run; not tuned."""
import pandas as pd

SCHEMA = {"k": "str", "x": "float", "y": "int", "s": "str"}


def f(df):
    return df["k"].value_counts(dropna=False).reset_index()
