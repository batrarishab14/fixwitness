import pandas as pd
import numpy as np


def f(df):
    out = df.copy()
    out['ma3'] = df['v'].rolling(3).mean()
    return out
