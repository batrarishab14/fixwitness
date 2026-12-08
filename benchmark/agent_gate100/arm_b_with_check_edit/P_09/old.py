import pandas as pd
import numpy as np

def f(df):
    return df.groupby(['region', 'prod'])['sales'].sum().unstack('prod').fillna(0)
