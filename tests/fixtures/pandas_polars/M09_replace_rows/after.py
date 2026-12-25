from __future__ import annotations
import polars as pl

def _replace_rows(indexed: pl.DataFrame, new_rows: pl.DataFrame, key: str) -> pl.DataFrame:
    if indexed.width == 0 or indexed.height == 0:
        return new_rows
    keep = indexed.filter(~pl.col(key).is_in(new_rows.get_column(key).to_list()))
    return pl.concat([keep, new_rows], how="diagonal_relaxed")
