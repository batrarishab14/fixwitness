from __future__ import annotations
import polars as pl

SCHEMA = {"team_id": "int", "pts": "int"}

def f(cur: pl.DataFrame, prev: pl.DataFrame) -> pl.DataFrame:
    m = cur.join(prev, on='team_id', how='inner', suffix='_p')
    return m.select('team_id', (pl.col('pts') - pl.col('pts_p')).alias('delta'))
