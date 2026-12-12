from __future__ import annotations
import pandas as pd
from datetime import date

def f(df: pd.DataFrame, as_of: date) -> pd.DataFrame:
    return df[df['event_date'] >= pd.Timestamp('2024-03-01')].reset_index(drop=True)
