import pandas as pd
import numpy as np


def f(df):
    out = df.copy()
    out['delta'] = out['v'].diff()
    return out
