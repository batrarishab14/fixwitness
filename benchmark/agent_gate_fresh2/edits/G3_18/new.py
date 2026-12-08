import pandas as pd
import numpy as np

def f(df):
    return (df.set_index('month')[['y']]
            .assign(L1=lambda x: x['y'].shift(1),
                    L2=lambda x: x['y'].shift(2),
                    L3=lambda x: x['y'].shift(3),
                    L4=lambda x: x['y'].shift(4),
                    L5=lambda x: x['y'].shift(5))
            .dropna()
            .reset_index())
