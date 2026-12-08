import pandas as pd
import numpy as np


def f(df):
    out = df.sort_values(['a', 'b'], ascending=[True, False])
    return out.reset_index(drop=True)
