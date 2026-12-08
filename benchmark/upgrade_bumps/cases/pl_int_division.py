"""Battery function pl_int_division (polars). Written before any run; not tuned."""
import polars as pl
import polars as pl

SCHEMA = {"k": "str", "x": "float", "y": "int", "s": "str"}


def f(df):
    return df.select(pl.col("y") / 2, pl.col("y") // 3)
