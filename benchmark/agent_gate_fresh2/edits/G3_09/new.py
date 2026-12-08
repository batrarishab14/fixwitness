import pandas as pd
import numpy as np

def f(df):
    wins = (df.groupby(['team', 'is_home'])
              .agg(n_wins=('win', 'sum'), n_games=('win', 'count')))
    totals = wins.groupby(level='team')[['n_wins', 'n_games']].sum()
    return ((totals['n_wins'] / totals['n_games'])
            .rename('win_pct')
            .reset_index())
