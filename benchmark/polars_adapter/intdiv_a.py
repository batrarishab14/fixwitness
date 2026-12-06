import polars as pl
SCHEMA = {"id": "str", "x": "int", "y": "float"}

def f(df):
    return df.select((pl.col("x") // 2).alias("h"))
