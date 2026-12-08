import numpy as np
import pandas as pd


def f(df):
    out = df.copy()
    out["tier"] = np.where(out["amount"] > 100, "big", "small")
    return out
