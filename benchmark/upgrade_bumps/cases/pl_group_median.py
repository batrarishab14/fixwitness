"""Battery function pl_group_median (polars). Written before any run; not tuned."""
import polars as pl
import polars as pl

SCHEMA = {"k": "str", "x": "float", "y": "int", "s": "str"}


def f(df):
    return df.group_by("k").agg(pl.col("x").median()).sort("k")
