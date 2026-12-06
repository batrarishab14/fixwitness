import polars as pl
SCHEMA = {"id": "str", "x": "int", "y": "float"}

def f(df):
    return df.sort("x", nulls_last=True)
