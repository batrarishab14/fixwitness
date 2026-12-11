from __future__ import annotations
from typing import List, Mapping, Optional
import polars as pl

def _team_value(df: Optional[pl.DataFrame], team_id: int, column: str) -> Optional[float]:
    if df is None or column not in df.columns or 'team_id' not in df.columns:
        return None
    rows = df.filter(pl.col('team_id') == team_id)[column]
    return float(rows[0]) if len(rows) else None
