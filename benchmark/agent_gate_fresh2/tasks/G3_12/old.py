import pandas as pd
import numpy as np

def f(df):
    out = df.copy()
    out['weekday'] = out['date'].dt.weekday
    counts = out.drop(columns='date').groupby('weekday').sum()
    return counts
