from __future__ import annotations
import polars as pl

SCHEMA = {"team_id": "int", "pts": "int"}

def f(cur: pl.DataFrame, prev: pl.DataFrame) -> pl.DataFrame:
    m = prev.join(cur, on='team_id', how='inner', suffix='_c')
    return m.select('team_id', (pl.col('pts_c') - pl.col('pts')).alias('delta'))
