import pandas as pd
import numpy as np


def f(df):
    return df.pivot_table(
        index='region',
        columns='prod',
        values='sales',
        aggfunc='sum',
        fill_value=0,
    )
