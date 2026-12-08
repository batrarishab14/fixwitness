import pandas as pd
import numpy as np


def f(df):
    out = df.melt(
        id_vars=['id'],
        value_vars=['q1', 'q2', 'q3'],
        var_name='quarter',
        value_name='value',
    )
    return out[['id', 'value', 'quarter']].reset_index(drop=True)
