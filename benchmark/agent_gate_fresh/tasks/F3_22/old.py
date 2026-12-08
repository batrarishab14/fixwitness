import pandas as pd
import numpy as np

def f(df):
    out = df.copy()
    for col in out.columns:
        if pd.api.types.is_numeric_dtype(out[col]):
            out[col] = out[col].fillna(out[col].mean())
        else:
            mode = out[col].mode()
            out[col] = out[col].fillna(mode.iloc[0] if len(mode) else 'unknown')
    return out
