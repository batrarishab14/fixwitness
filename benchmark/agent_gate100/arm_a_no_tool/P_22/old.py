import pandas as pd
import numpy as np

def f(df):
    return df.groupby(pd.Grouper(key='ts', freq='D'))['v'].sum().reset_index()
