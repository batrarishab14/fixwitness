from __future__ import annotations
import numpy as np
import pandas as pd
def name_len(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out['n'] = out['name'].fillna('').str.len()
    return out
