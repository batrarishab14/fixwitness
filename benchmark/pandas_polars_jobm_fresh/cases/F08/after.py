from __future__ import annotations
import numpy as np
import pandas as pd
def margin(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out['margin'] = (out['price'] - out['cost']) / out['price'].where(out['price'] != 0, 1)
    return out
