import pandas as pd
import numpy as np

def f(df):
    out = df.sort_values('updated_at')
    out = out.drop_duplicates(subset=['order_id'], keep='last')
    return out.sort_values('order_id').reset_index(drop=True)
