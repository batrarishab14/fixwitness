import pandas as pd
import numpy as np


def f(df):
    out = df.drop_duplicates(subset='k', keep='first')
    return out.sort_values('k', kind='stable').reset_index(drop=True)
