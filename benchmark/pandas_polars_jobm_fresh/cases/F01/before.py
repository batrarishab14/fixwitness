from __future__ import annotations
import numpy as np
import pandas as pd
def clip_ratio(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out['ratio'] = (out['clicks'] / out['views']).clip(upper=1.0)
    return out
