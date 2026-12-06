import polars as pl
SCHEMA = {"id": "str", "x": "int", "y": "float"}

def f(df):
    return df.group_by("id").agg(pl.col("x").filter(pl.col("x") > 0).sum()).filter(pl.col("x") > 0)
