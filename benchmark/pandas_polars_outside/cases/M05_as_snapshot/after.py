from __future__ import annotations
import polars as pl

_ID_COLUMNS = ('team_id', 'team_name')

def as_snapshot(frame: pl.DataFrame) -> pl.DataFrame:
    """A live totals frame in the shape a stored snapshot row has (team id,
    name and one column per category code), to stand in as a range's end."""
    keep = [c for c in frame.columns
            if c in _ID_COLUMNS or frame.schema[c].is_numeric() or frame.schema[c] == pl.Boolean]
    return frame.select(keep)
