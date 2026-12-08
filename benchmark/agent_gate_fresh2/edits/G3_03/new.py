import pandas as pd
import numpy as np

def f(df):
    return df.assign(val=lambda x: x['val'] / x.groupby('grp')['val'].transform('max'))
