import pandas as pd
import numpy as np

def f(df):
    return df.groupby('g').apply(lambda x: x.loc[x['v'].idxmax()]).reset_index(drop=True)
