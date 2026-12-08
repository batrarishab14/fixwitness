import pandas as pd
import numpy as np

def f(df):
    d = df.dropna(subset=['g'])
    d = d.sort_values(['g', 'v'], ascending=[True, False], kind='stable')
    d = d.drop_duplicates(subset=['g'], keep='first').reset_index(drop=True)
    return d.drop(columns=['g'])
