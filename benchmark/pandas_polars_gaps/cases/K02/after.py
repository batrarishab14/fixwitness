from __future__ import annotations
import pandas as pd
from datetime import date

def f(df: pd.DataFrame, as_of: date) -> pd.DataFrame:
    cutoff = pd.Timestamp(as_of) - pd.DateOffset(months=12)
    return df[df['event_date'] >= cutoff].reset_index(drop=True)
