import pandas as pd
import numpy as np


def f(df):
    m = df['name'].str.startswith(('ab', 'cd'), na=False)
    return df[m]
