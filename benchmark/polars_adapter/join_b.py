import polars as pl
SCHEMA = {"id": "str", "x": "int", "y": "float"}

def f(df):
    return df.join(df, on="id", how="inner", nulls_equal=True)
