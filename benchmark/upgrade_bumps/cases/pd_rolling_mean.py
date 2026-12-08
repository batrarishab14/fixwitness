"""Battery function pd_rolling_mean (pandas). Written before any run; not tuned."""
import pandas as pd

SCHEMA = {"k": "str", "x": "float", "y": "int", "s": "str"}


def f(df):
    return df.sort_values("y")["x"].rolling(2, min_periods=1).mean()
