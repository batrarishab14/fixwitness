from __future__ import annotations
import numpy as np
import pandas as pd
def latest_per_user(df: pd.DataFrame) -> pd.DataFrame:
    return df.sort_values('seen_at', ascending=False).drop_duplicates(subset=['user_id'], keep='first')
