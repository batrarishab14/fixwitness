import numpy as np
import pandas as pd


def f(df):
    out = df.copy()
    out["flag"] = np.where((out["amount"] > 0) & out["cust"].notna(), True, False)
    return out
