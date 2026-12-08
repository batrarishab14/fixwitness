import pandas as pd
import numpy as np

def f(df):
    out = df.copy()
    out = out.sort_values('date')
    out['rest'] = out.groupby('team')['date'].diff().dt.days - 1
    return out
