import pandas as pd
import numpy as np

def f(df):
    means = {}
    for dept, sub in df.groupby('dept'):
        means[dept] = sub['salary'].mean()
    out = df.copy()
    out['dept_avg'] = out['dept'].map(means)
    out = out[out['salary'] > out['dept_avg']]
    return out.sort_values(['dept', 'salary'], ascending=[True, False]).reset_index(drop=True)
