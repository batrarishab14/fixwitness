"""M21 / polars #16145: sort before a rolling aggregation returned corrupt ids on 0.20.25 (fixed in PR 16186)."""
import polars as pl

SCHEMA = {"id": "int", "time": "timestamp"}


def f(df):
    return (df.sort("id").rolling(index_column="time", group_by="id", period="1d", offset="0d", closed="right")
            .agg().select("id"))
