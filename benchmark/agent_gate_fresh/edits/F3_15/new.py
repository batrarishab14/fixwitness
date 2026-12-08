import pandas as pd
import numpy as np

def f(df):
    out = df.copy()
    out['dept_avg'] = out.groupby('dept')['salary'].transform('mean')
    out = out[out['salary'] > out['dept_avg']]
    return out.sort_values(['dept', 'salary'], ascending=[True, False]).reset_index(drop=True)
