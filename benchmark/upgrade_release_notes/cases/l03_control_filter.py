"""control."""
import polars as pl
SCHEMA = {"k": "str", "v": "int"}


def f(df):
    return df.filter(pl.col("v") > 0).sort("v", "k")
