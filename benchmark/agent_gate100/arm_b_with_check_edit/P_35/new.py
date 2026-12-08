import pandas as pd
import numpy as np

def f(df):
    users = df.groupby('g')['u'].nunique(dropna=False).rename('users')
    total = df.groupby('g')['x'].sum().rename('total')
    return pd.concat([users, total], axis=1).reset_index()
