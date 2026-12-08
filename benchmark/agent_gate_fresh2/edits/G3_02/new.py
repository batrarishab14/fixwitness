import pandas as pd
import numpy as np

def f(df):
    return (df.copy()
            .assign(y=lambda x: (x['y'] - x['baseline']).dropna().cumsum())
            .assign(baseline=lambda x: x['baseline'] + x['y'].dropna().shift(1).fillna(0)))
