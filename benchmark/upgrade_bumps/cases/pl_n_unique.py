"""Battery function pl_n_unique (polars). Written before any run; not tuned."""
import polars as pl
import polars as pl

SCHEMA = {"k": "str", "x": "float", "y": "int", "s": "str"}


def f(df):
    return df.group_by("k").agg(pl.col("s").n_unique()).sort("k")
