import pandas as pd
import numpy as np

def f(df):
    return pd.DataFrame(dict(
        x=df['x'].sort_values().values,
        z=df.loc[df['x'].sort_values().index, 'y'].cumsum().values))
