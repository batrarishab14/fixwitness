from __future__ import annotations
import pandas as pd
from datetime import date

def f(df: pd.DataFrame, as_of: date) -> pd.DataFrame:
    cutoff = pd.Timestamp(as_of) - pd.to_timedelta(90, unit='D')
    out = df.loc[df['event_date'].gt(cutoff)]
    return out.reset_index(drop=True)
