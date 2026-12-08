import pandas as pd


def f(df):
    # keep the latest row per id (by ts), dropping null ids as groupby did
    return (
        df.sort_values('ts')
          .dropna(subset=['id'])
          .drop_duplicates(subset='id', keep='last')
    )
