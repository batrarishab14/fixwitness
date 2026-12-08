import pandas as pd
import numpy as np

def f(df):
    return (pd.pivot_table(df, values='rest',
                           index=['game_id', 'date'],
                           columns='variable')
            .rename(columns={'away_team': 'away_rest',
                             'home_team': 'home_rest'})
            .reset_index())
