"""Battery function pl_unique_first (polars). Written before any run; not tuned."""
import polars as pl
import polars as pl

SCHEMA = {"k": "str", "x": "float", "y": "int", "s": "str"}


def f(df):
    return df.unique(subset=["k"], keep="first", maintain_order=True)
