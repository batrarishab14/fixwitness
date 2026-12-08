import pandas as pd
import numpy as np

def f(df):
    out = df.sort_values('mean_score', ascending=False).copy()
    labels = out['kernel'].map(str) + '_' + out['C'].map(str) + '_' + out['gamma'].map(str)
    out = out.set_index(labels).rename_axis('config')
    out['rank'] = out['mean_score'].rank(ascending=False, method='min')
    return out[['kernel', 'C', 'gamma', 'mean_score', 'rank']]
