import polars as pl
SCHEMA = {"id": "str", "x": "int", "y": "float"}

def f(df):
    return df.unique(subset=["id"], keep="last", maintain_order=True)
