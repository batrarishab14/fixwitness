from __future__ import annotations
import numpy as np
import pandas as pd
def cap_weights(df: pd.DataFrame, weights: dict[str, float]) -> pd.DataFrame:
    out = df.copy()
    for c, w in weights.items():
        if c in out.columns:
            out[c] = out[c] * min(w, 1.0)
    return out
