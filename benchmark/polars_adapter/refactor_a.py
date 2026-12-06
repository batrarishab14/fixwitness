import polars as pl
SCHEMA = {"id": "str", "x": "int", "y": "float"}

def f(df):
    return df.filter(pl.col("x") > 0).group_by("id").agg(pl.col("x").sum())
