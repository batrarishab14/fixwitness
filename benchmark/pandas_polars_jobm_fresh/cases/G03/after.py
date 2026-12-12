from __future__ import annotations
import numpy as np
import pandas as pd
def fill_score(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out.loc[out['score'].isna(), 'score'] = 0.0
    return out
