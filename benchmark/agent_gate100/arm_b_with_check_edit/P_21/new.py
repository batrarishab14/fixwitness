import pandas as pd
import numpy as np

def f(df):
    return df.dropna(subset=['k']).drop_duplicates(subset=['k'], keep='first').reset_index(drop=True)
