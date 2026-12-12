from __future__ import annotations
import polars as pl

SCHEMA = {"team_id": "int", "pts": "int"}

def f(df: pl.DataFrame) -> pl.DataFrame:
    return df.filter(pl.col('pts').gt(10))
