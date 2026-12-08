"""Battery function pl_self_join (polars). Written before any run; not tuned."""
import polars as pl
import polars as pl

SCHEMA = {"k": "str", "x": "float", "y": "int", "s": "str"}


def f(df):
    return df.join(df.group_by("k").agg(pl.col("x").mean().alias("m")), on="k")
