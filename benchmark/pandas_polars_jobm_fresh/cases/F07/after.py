from __future__ import annotations
import numpy as np
import pandas as pd
def top_total(df: pd.DataFrame) -> pd.DataFrame:
    return df.groupby('region', as_index=False, dropna=False)['sales'].sum()
