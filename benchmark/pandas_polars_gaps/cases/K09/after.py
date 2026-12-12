from __future__ import annotations
import polars as pl

def f(df: pl.DataFrame) -> pl.DataFrame:
    return df.filter(pl.col('pts').gt(10))
