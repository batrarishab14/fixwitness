import pandas as pd
import numpy as np

def f(df):
    by_game = pd.pivot_table(df, values='rest',
                             index=['game_id', 'date'],
                             columns='variable')
    by_game = by_game.rename(columns={'away_team': 'away_rest',
                                      'home_team': 'home_rest'})
    return by_game.reset_index()
