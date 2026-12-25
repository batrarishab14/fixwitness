"""Polars 1.0 upgrade guide: cumsum (deprecated in 0.19.14) was removed in favour of cum_sum."""
import polars as pl
SCHEMA = {"v": "int"}


def f(df):
    return df.select(pl.col("v").cumsum())
