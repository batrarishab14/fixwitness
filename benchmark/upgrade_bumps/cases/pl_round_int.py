"""Battery function pl_round_int (polars). Written before any run; not tuned."""
import polars as pl
import polars as pl

SCHEMA = {"k": "str", "x": "float", "y": "int", "s": "str"}


def f(df):
    return df.select(pl.col("x").round(0).cast(pl.Int64).alias("r"))
