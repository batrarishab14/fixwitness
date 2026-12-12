from __future__ import annotations
import numpy as np
import pandas as pd
def name_len(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out['n'] = out['name'].map(lambda s: len(s) if isinstance(s, str) else float('nan'))
    return out
