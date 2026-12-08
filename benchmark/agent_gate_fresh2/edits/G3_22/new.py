import pandas as pd
import numpy as np

def f(df):
    return (df.sort_values('updated_at')
            .drop_duplicates(subset=['order_id'], keep='last')
            .sort_values('order_id')
            .reset_index(drop=True))
