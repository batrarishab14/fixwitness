import pandas as pd
import numpy as np

def f(df):
    return df.sort_values('ts').groupby('id').tail(1)
