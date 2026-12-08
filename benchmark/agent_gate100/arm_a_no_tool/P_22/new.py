import pandas as pd
import numpy as np


def f(df):
    return df.set_index('ts')['v'].resample('D').sum().reset_index()
