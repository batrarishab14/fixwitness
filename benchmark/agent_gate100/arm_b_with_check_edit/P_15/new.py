import pandas as pd
import numpy as np

def f(df):
    return df['cat'].value_counts().rename_axis('cat').reset_index(name='n')
