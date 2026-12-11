from __future__ import annotations
import pandas as pd

_ID_COLUMNS = ('team_id', 'team_name')

def as_snapshot(frame: pd.DataFrame) -> pd.DataFrame:
    """A live totals frame in the shape a stored snapshot row has (team id,
    name and one column per category code), to stand in as a range's end."""
    keep = [c for c in frame.columns if c in _ID_COLUMNS or pd.api.types.is_numeric_dtype(frame[c])]
    return frame[keep].copy()
