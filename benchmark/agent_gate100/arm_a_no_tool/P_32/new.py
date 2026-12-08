import pandas as pd
import numpy as np

def f(df):
    return df[df['k'].duplicated(keep=False) & df['k'].notna()]
