import pandas as pd
import numpy as np

def f(df):
    return df[(df['city'] == 'Paris') | (df['city'] == 'Rome') | (df['city'] == 'Oslo')]
