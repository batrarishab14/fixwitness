from __future__ import annotations
import polars as pl

def _append_dedup(base: pl.DataFrame, new: pl.DataFrame, keys: list[str]) -> pl.DataFrame:
    if base.width == 0:
        combined = new
    elif new.width == 0:
        combined = base
    else:
        combined = pl.concat([base, new], how="diagonal_relaxed")
    return combined.unique(subset=keys, keep="last", maintain_order=True)
