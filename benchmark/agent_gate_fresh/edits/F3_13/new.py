import pandas as pd
import numpy as np

def f(df):
    out = df.sort_values(['sensor', 'ts']).reset_index(drop=True)
    out['prev_reading'] = out.groupby('sensor')['reading'].shift(1)
    out['delta'] = out['reading'] - out['prev_reading']
    return out
