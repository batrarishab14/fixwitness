"""control."""
import polars as pl
SCHEMA = {"k": "str", "v": "int"}


def f(df):
    return df.group_by("k").agg(pl.col("v").sum().alias("s")).sort("k")
