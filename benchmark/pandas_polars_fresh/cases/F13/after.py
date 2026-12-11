from __future__ import annotations
from typing import Optional
import pandas as pd

RATIO_CATEGORIES: dict[str, tuple[str, str]] = {
    'FG%': ('FGM', 'FGA'),
    'FT%': ('FTM', 'FTA'),
    '3P%': ('3PM', '3PA'),
    'A/TO': ('AST', 'TO'),
    'FTR': ('FTA', 'FGA'),
    'PPM': ('PTS', 'MIN'),
    'PPG': ('PTS', 'GP'),
    'RPG': ('REB', 'GP'),
    'APG': ('AST', 'GP'),
    'BPG': ('BLK', 'GP'),
    'SPG': ('STL', 'GP'),
    'TOPG': ('TO', 'GP'),
    '3PG': ('3PM', 'GP'),
    'MPG': ('MIN', 'GP'),
}

# Categories that are derived rather than counted, and so are never divided by
# games played. Named PERCENTAGE_CATEGORIES when FG% and FT% were the only two.
DERIVED_CATEGORIES = frozenset(RATIO_CATEGORIES)

def compute_delta(end_df: pd.DataFrame, start_df: Optional[pd.DataFrame]) -> pd.DataFrame:
        """Compute per-team delta between end and start snapshots.

        Both frames are keyed by category code and carry whatever categories the
        league scores, so the counting columns are read off the frame rather than
        listed here. A ratio category cannot be differenced -- the delta of two
        cumulative percentages is meaningless -- so it is rebuilt from its
        made/attempted sources after they have been differenced."""
        id_cols = ['team_id', 'team_name']
        counting_cols = [c for c in end_df.columns
                         if c not in id_cols and c not in DERIVED_CATEGORIES]

        if start_df is None or start_df.empty:
            delta = end_df[id_cols + counting_cols].copy()
        else:
            shared = [c for c in counting_cols if c in start_df.columns]
            merged = end_df.merge(start_df[['team_id'] + shared], on='team_id', how='outer', suffixes=('_end', '_start'))
            delta = pd.DataFrame()
            delta['team_id'] = merged['team_id']
            delta['team_name'] = end_df.set_index('team_id').loc[merged['team_id'].values, 'team_name'].values
            for col in counting_cols:
                if col in shared:
                    delta[col] = merged[f'{col}_end'] - merged[f'{col}_start']
                else:
                    delta[col] = merged[col]

        for category, (numerator, denominator) in RATIO_CATEGORIES.items():
            if category not in end_df.columns:
                continue
            if numerator in delta.columns and denominator in delta.columns:
                delta[category] = (delta[numerator] / delta[denominator].replace(0, float('nan'))).fillna(0)
        return delta

SCHEMA = {"team_id": "int", "team_name": "str", "PTS": "int", "REB": "int"}
