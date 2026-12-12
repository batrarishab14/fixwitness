from __future__ import annotations
import pandas as pd

def f(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    if 'discount' not in out.columns:
        out['discount'] = 0.0
    out['net'] = out['price'] * (1 - out['discount'])
    return out
