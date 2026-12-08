import pandas as pd
import numpy as np


def f(df):
    return df.query("(a > 3 and b == 'x') or c < 0.5")
