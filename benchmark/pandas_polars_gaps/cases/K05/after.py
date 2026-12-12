from __future__ import annotations
import polars as pl

def f(df: pl.DataFrame) -> pl.DataFrame:
    df = df.with_columns(pl.lit(0.0).alias('discount')) if len([c for c in df.columns if c == 'discount']) == 0 else df
    return df.with_columns((pl.col('price') - pl.col('price') * pl.col('discount')).alias('net'))
