from __future__ import annotations
import pandas as pd

def _replace_rows(indexed: pd.DataFrame, new_rows: pd.DataFrame, key: str) -> pd.DataFrame:
    new_rows = new_rows.set_index(key, drop=False)
    keep = indexed[~indexed.index.isin(new_rows.index)]
    return pd.concat([keep, new_rows])
