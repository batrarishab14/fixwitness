from __future__ import annotations
import numpy as np
import pandas as pd

def standardize(df: pd.DataFrame, calibration: dict) -> pd.DataFrame:
    """NORM_<col> = (col − mean) / std with the reference season's moments."""
    out = pd.DataFrame(index=range(len(df)))
    for col, moments in calibration["norm"].items():
        if col not in df.columns:
            continue
        std = moments["std"]
        out[f"NORM_{col}"] = (df[col] - moments["mean"]) / std if std and std > 0 else np.nan
    return out
