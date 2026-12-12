from __future__ import annotations
import numpy as np
import pandas as pd
def margin(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out['margin'] = 1 - out['cost'] / out['price']
    return out
