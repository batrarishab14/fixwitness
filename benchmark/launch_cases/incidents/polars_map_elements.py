"""Reporter repro from public issue pola-rs/polars#31401 (map_elements without return_dtype returns all nulls when fn returns None for the dummy input; regression in 1.36).
Expressions are the reporter's; the wrapper is ours."""
import polars as pl
SCHEMA = {"name": "str", "n": "int"}

def f(df):
    return df.select(
        upper=pl.col("name").map_elements(lambda s: s.upper() if s else None),
        ratio=pl.col("n").map_elements(lambda x: 12 // (x - 1) if x > 1 else None),
    )
