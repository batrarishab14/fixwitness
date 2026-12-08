import pandas as pd
import numpy as np

def f(df):
    wins = (df.groupby(['team', 'is_home'])
              .agg(n_wins=('win', 'sum'), n_games=('win', 'count')))
    win_percent = wins.groupby(level='team').apply(
        lambda x: x.n_wins.sum() / x.n_games.sum())
    return win_percent.rename('win_pct').reset_index()
