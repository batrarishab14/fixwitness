import pandas as pd
import numpy as np

def f(df):
    return df.groupby('cat').size().reset_index(name='n').sort_values('n', ascending=False)
