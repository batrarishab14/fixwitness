from __future__ import annotations
import polars as pl

def f(df: pl.DataFrame) -> pl.DataFrame:
    if 'discount' not in df.columns:
        df = df.with_columns(pl.lit(0.05).alias('discount'))
    return df.with_columns((pl.col('price') * (1 - pl.col('discount'))).alias('net'))
