"""Control: a plain group-by sum, expected identical across pandas releases."""
import pandas as pd

SCHEMA = {"cust": "str", "amount": "int"}


def f(df):
    return df.groupby("cust")["amount"].sum()
