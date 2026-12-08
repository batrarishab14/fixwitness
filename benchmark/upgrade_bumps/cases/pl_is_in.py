"""Battery function pl_is_in (polars). Written before any run; not tuned."""
import polars as pl
import polars as pl

SCHEMA = {"k": "str", "x": "float", "y": "int", "s": "str"}


def f(df):
    return df.select(pl.col("k").is_in(["a", "b"]).alias("hit"))
