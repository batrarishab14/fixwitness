import pandas as pd
import numpy as np

def f(df):
    return df[df['city'].isin(['Paris', 'Rome', 'Oslo'])]
