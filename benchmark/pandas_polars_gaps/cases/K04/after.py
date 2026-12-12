from __future__ import annotations
import pandas as pd

def f(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out['discount'] = out['discount'] if 'discount' in out.columns else 0.0
    out['net'] = out['price'] - out['price'] * out['discount']
    return out
