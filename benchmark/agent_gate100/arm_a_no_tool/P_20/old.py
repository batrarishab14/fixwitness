import pandas as pd
import numpy as np

def f(df):
    return df.groupby('g', group_keys=False).apply(lambda x: x.nlargest(2, 'v'))
