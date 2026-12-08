import pandas as pd
import numpy as np

def f(df):
    return (
        df.sort_values('updated', kind='mergesort')
        .drop_duplicates('cust_id', keep='last')
        .sort_values('cust_id')
        .reset_index(drop=True)
    )
