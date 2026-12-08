import pandas as pd
import numpy as np

def f(df):
    out = df.melt(id_vars='store', value_vars=['q1', 'q2', 'q3'],
                  var_name='quarter', value_name='sales')
    return out[['store', 'quarter', 'sales']]
