from __future__ import annotations
import polars as pl
from datetime import date

def f(df: pl.DataFrame, as_of: date) -> pl.DataFrame:
    return df.filter(pl.col('event_date') > pl.lit(as_of) - pl.duration(days=14))
