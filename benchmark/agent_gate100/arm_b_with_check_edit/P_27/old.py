import pandas as pd
import numpy as np

def f(df):
    out = df.sort_values('b', ascending=False, kind='stable')
    out = out.sort_values('a', ascending=True, kind='stable')
    return out.reset_index(drop=True)
