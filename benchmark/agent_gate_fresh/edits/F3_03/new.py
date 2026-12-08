import pandas as pd
import numpy as np

def f(df):
    grouped = df.groupby('animal')
    top_idx = grouped['weight'].idxmax()
    out = grouped.agg(max_weight=('weight', 'max'), n=('weight', 'size'))
    out['heaviest_size'] = df.loc[top_idx.to_numpy(), 'size'].to_numpy()
    return out.reset_index()[['animal', 'heaviest_size', 'max_weight', 'n']]
