from __future__ import annotations
import numpy as np
import pandas as pd
def normalise(df: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    out = df.copy()
    for col, p in cfg['norm'].items():
        if col in out.columns:
            out[col] = out[col].sub(p['mu']).div(p['sigma']) if p['sigma'] else 0.0
    return out
