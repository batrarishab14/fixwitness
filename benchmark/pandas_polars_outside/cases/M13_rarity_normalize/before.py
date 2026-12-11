from __future__ import annotations
import numpy as np
import pandas as pd

RARITY_GRID = np.round(np.linspace(-4.0, 4.0, 161), 2)

def rarity_scores(values: pd.Series, quantiles: list[float]) -> pd.Series:
    """Normal score of each value by its rank in the reference season:
    ``quantiles`` are the season's values at the normal scores RARITY_GRID. A
    value the season repeats (a tie over several grid points) gets the middle
    of its stretch. Rising, and bounded by the grid's ends."""
    q = np.asarray(quantiles, dtype=float)
    v = values.to_numpy(dtype=float)
    lo = np.searchsorted(q, v, side="left")
    hi = np.searchsorted(q, v, side="right")
    last = len(q) - 1
    # between two grid points: linear in the value; on a tie: the stretch's middle
    left = np.clip(lo - 1, 0, last)
    right = np.clip(lo, 0, last)
    span = q[right] - q[left]
    frac = np.divide(v - q[left], span, out=np.zeros_like(v), where=span > 0)
    between = RARITY_GRID[left] + frac * (RARITY_GRID[right] - RARITY_GRID[left])
    tied = (RARITY_GRID[np.clip(lo, 0, last)] + RARITY_GRID[np.clip(hi - 1, 0, last)]) / 2.0
    out = np.where(hi > lo, tied, between)
    return pd.Series(out, index=values.index).where(values.notna())

def rarity_normalize(df: pd.DataFrame, calibration: dict) -> pd.DataFrame:
    """RARE_<col> = the column's value as a normal score of its rank in the
    reference season (the bust side's scale)."""
    out = pd.DataFrame(index=df.index)
    for col, quantiles in calibration.get("rarity", {}).items():
        if col in df.columns:
            out[f"RARE_{col}"] = rarity_scores(df[col], quantiles)
    return out
