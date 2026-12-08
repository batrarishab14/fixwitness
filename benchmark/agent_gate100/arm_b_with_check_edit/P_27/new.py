import pandas as pd
import numpy as np

def f(df):
    return df.sort_values(['a', 'b'], ascending=[True, False], kind='stable').reset_index(drop=True)
