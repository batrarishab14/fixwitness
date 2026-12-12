from __future__ import annotations
import numpy as np
import pandas as pd
def clip_ratio(df: pd.DataFrame) -> pd.DataFrame:
    return df.assign(ratio=(df['clicks'] / df['views']).clip(upper=1.0))
