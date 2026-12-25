"""Control: filter, expected identical across polars releases."""
import polars as pl

SCHEMA = {"id": "int", "amount": "int"}


def f(df):
    return df.filter(pl.col("amount") > 0)
