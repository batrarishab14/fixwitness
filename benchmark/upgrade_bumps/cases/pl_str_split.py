"""Battery function pl_str_split (polars). Written before any run; not tuned."""
import polars as pl
import polars as pl

SCHEMA = {"k": "str", "x": "float", "y": "int", "s": "str"}


def f(df):
    return df.select(pl.col("s").str.split("-").list.first().alias("p"))
