import pandas as pd
import numpy as np

def f(df):
    out = df.sort_values(['team', 'date'])
    out = out.drop_duplicates(subset=['team', 'game_id'], keep='last')
    out['n_games'] = out.groupby('team')['game_id'].transform('size')
    return out
