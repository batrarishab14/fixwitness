from __future__ import annotations
from typing import Iterable, Optional, Sequence
import math
import polars as pl

def _isna(v) -> bool:
    return v is None or (isinstance(v, float) and math.isnan(v))

def _raw_stats(frame: Optional[pl.DataFrame], categories: Sequence[str]):
    """{team_id: {category: raw total}} of a totals frame; None without one."""
    if frame is None:
        return None
    cats = [c for c in categories if c in frame.columns]
    return {
        int(row['team_id']): {c: float(row[c]) for c in cats if not _isna(row[c])}
        for row in frame.iter_rows(named=True)
    }
