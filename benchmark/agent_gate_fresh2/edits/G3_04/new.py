import pandas as pd
import numpy as np

def f(df):
    prev_cum = (df.groupby('grp')['w'].shift(1).fillna(0)
                  .groupby(df['grp']).cumsum())
    half_dev = (df['w'] - df.groupby('grp')['w'].transform('sum')) / 2
    return df.assign(pos=prev_cum + half_dev)
