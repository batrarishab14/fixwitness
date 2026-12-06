import polars as pl
SCHEMA = {"id": "str", "x": "int", "y": "float"}

def f(df):
    return df.select(pl.col("y").fill_null(0.0).alias("y"))
