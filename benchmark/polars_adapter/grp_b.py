import polars as pl
SCHEMA = {"id": "str", "x": "int", "y": "float"}

def f(df):
    return df.group_by("id", maintain_order=True).agg(pl.col("x").sum())
