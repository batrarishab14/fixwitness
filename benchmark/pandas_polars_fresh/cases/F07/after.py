from __future__ import annotations
from typing import List, Mapping, Optional
import pandas as pd

def _team_value(df: Optional[pd.DataFrame], team_id: int, column: str) -> Optional[float]:
    if df is None or column not in df.columns or 'team_id' not in df.columns:
        return None
    rows = df.loc[df['team_id'] == team_id, column]
    return float(rows.iloc[-1]) if not rows.empty else None
