"""Battery function pl_rolling_mean (polars). Written before any run; not tuned."""
import polars as pl
import polars as pl

SCHEMA = {"k": "str", "x": "float", "y": "int", "s": "str"}


def f(df):
    return df.sort("y").select(pl.col("x").rolling_mean(2, min_samples=1))
