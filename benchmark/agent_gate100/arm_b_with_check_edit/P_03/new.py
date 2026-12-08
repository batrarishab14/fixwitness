import pandas as pd
import numpy as np

def f(df):
    # groupby dropped rows with a missing id; keep that behaviour
    kept = df.loc[df['id'].notna()]
    return kept.sort_values('ts').drop_duplicates('id', keep='last')
