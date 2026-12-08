import pandas as pd
import numpy as np

def f(df):
    rows = []
    for animal, sub in df.groupby('animal'):
        top = sub.loc[sub['weight'].idxmax()]
        rows.append({
            'animal': animal,
            'heaviest_size': top['size'],
            'max_weight': sub['weight'].max(),
            'n': len(sub),
        })
    out = pd.DataFrame(rows)
    return out.sort_values('animal').reset_index(drop=True)
