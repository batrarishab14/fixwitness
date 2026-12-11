from __future__ import annotations
import polars as pl

_STAT_SPECS = {
    '3P%': {'att': 'fg3a', 'mk': 'fg3m', 'pct': 'fg3_pct', 'current_min_att': 40, 'baseline_min_att_per_season': 75},
    'FT%': {'att': 'fta', 'mk': 'ftm', 'pct': 'ft_pct', 'current_min_att': 40, 'baseline_min_att_per_season': 75},
    'FG%': {'att': 'fga', 'mk': 'fgm', 'pct': 'fg_pct', 'current_min_att': 100, 'baseline_min_att_per_season': 150},
}

def _player_pct_map(df: pl.DataFrame, player_id: int) -> dict[str, float]:
    """Attempt-weighted 3P%/FT%/FG% for one player out of an
    aggregate_shooting_by_player frame. Empty dict if the player isn't in it
    (rookie, or no prior-season rows)."""
    if df.is_empty():
        return {}
    rows = df.filter(pl.col('player_id') == player_id)
    if rows.is_empty():
        return {}
    row = rows.row(0, named=True)
    return {name: float(row[spec['pct']]) * 100 for name, spec in _STAT_SPECS.items()}
