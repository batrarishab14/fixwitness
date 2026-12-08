import pandas as pd
import numpy as np

def f(df):
    out = df.copy()
    rank = df.groupby('team')['points'].rank(method='first', ascending=False, na_option='bottom')
    out['rank_in_team'] = rank.fillna(0).astype(int)
    return out
