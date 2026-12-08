import pandas as pd
import numpy as np

def f(df):
    return (df.assign(dy=lambda x: x.groupby('region')['y'].diff())
            .assign(ldy=lambda x: x.groupby('region')['dy'].shift())
            .dropna(subset=['dy']))
