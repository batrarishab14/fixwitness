"""Control: filter and sort, expected identical across pandas releases."""
import pandas as pd

SCHEMA = {"id": "int", "amount": "int"}


def f(df):
    return df[df.amount > 0].sort_values("id", kind="stable")
