import pandas as pd
import numpy as np

def f(df):
    d = df.dropna(subset=['region', 'product'])
    out = d.pivot_table(index='region', columns='product', values='units',
                        aggfunc='sum', fill_value=0)
    return out.rename_axis(columns=None).reset_index()
