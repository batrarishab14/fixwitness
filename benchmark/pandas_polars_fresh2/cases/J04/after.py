from __future__ import annotations
import math
import pandas as pd

def _first_number(df: pd.DataFrame, column: str) -> float:
    """First value of `column` as a float, NaN when the column is missing or empty (None)."""
    if column not in df.columns:
        return math.nan
    value = pd.to_numeric(df[column], errors='coerce').to_numpy()[0]
    return float(value)
