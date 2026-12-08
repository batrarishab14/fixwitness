import pandas as pd
import numpy as np

def f(df):
    top = df.sort_values(['g', 'v'], ascending=[True, False])
    return top.groupby('g').head(2)
