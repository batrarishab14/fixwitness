import pandas as pd
import numpy as np

def f(df):
    return df.groupby('hour').median().reset_index()
