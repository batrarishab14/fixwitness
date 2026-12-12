from __future__ import annotations
import numpy as np
import pandas as pd
def tier(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out['tier'] = np.where(~(out['spend'] < 100), 'gold', 'basic')
    return out
