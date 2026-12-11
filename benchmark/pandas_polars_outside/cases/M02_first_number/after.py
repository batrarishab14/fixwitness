from __future__ import annotations
import math
import polars as pl

def _first_number(df: pl.DataFrame, column: str) -> float:
    """First value of `column` as a float, NaN when the column is missing or empty (None)."""
    if column not in df.columns:
        return math.nan
    value = df[column][0]
    try:
        return float(value)
    except (TypeError, ValueError):
        return math.nan
