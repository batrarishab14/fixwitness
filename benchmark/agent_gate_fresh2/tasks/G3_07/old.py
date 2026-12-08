import pandas as pd
import numpy as np

def f(df):
    delta = (df['home_rest'] - df['away_rest']).dropna().astype(int)
    counts = (delta.value_counts()
              .reindex(np.arange(delta.min(), delta.max() + 1), fill_value=0)
              .sort_index()
              .rename('games')
              .rename_axis('diff')
              .reset_index())
    return counts
