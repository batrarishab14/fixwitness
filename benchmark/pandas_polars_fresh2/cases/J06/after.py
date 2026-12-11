from __future__ import annotations
import pandas as pd

def _append_dedup(base: pd.DataFrame, new: pd.DataFrame, keys: list[str]) -> pd.DataFrame:
    combined = pd.concat([base, new], ignore_index=True)
    return combined.drop_duplicates(subset=keys, keep="last").reset_index(drop=True).copy()
