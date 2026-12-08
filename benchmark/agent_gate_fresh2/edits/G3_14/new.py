import pandas as pd
import numpy as np

def f(df):
    return (df.sort_values('x')
            .assign(ecdf=lambda d: d['w'].cumsum().pipe(lambda c: c / c.max()))
            .reset_index(drop=True))
