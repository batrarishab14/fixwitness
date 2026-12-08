import pandas as pd
import numpy as np

def f(df):
    return (df.sort_values(['team', 'date'])
            .drop_duplicates(subset=['team', 'game_id'], keep='last')
            .assign(n_games=lambda x: x.groupby('team')['game_id'].transform('size')))
