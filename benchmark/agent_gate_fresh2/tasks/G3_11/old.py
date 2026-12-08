import pandas as pd
import numpy as np

def f(df):
    out = (
        pd.melt(df, id_vars=['game_id', 'date', 'home_win'],
                value_vars=['home_team', 'away_team'],
                var_name='is_home', value_name='team')
        .assign(win=lambda x: x.home_win == (x.is_home == 'home_team'))
        .groupby(['team', 'is_home'])
        .win
        .agg(['sum', 'count', 'mean'])
        .rename(columns=dict(sum='n_wins', count='n_games', mean='win_pct'))
    )
    return out
