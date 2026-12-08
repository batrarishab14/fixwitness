import pandas as pd
import numpy as np

def f(df):
    x = df['x'].sort_values()
    z = df.loc[x.index, 'y'].cumsum()
    return pd.DataFrame(dict(x=x.values, z=z.values))
