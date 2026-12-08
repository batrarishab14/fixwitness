import pandas as pd
import numpy as np

def f(df):
    out = df.sort_values('mean_score', ascending=False).copy()
    out = out.set_index(
        out.apply(lambda r: '_'.join(str(v) for v in (r['kernel'], r['C'], r['gamma'])), axis=1)
    ).rename_axis('config')
    out['rank'] = out['mean_score'].rank(ascending=False, method='min')
    return out[['kernel', 'C', 'gamma', 'mean_score', 'rank']]
