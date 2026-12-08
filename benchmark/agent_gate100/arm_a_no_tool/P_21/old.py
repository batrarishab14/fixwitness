import pandas as pd
import numpy as np

def f(df):
    return df.groupby('k', as_index=False).first()
