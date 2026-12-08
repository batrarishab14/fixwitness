import pandas as pd
import numpy as np

def f(df):
    numeric = [c for c in df.columns if pd.api.types.is_numeric_dtype(df[c])]
    other = [c for c in df.columns if c not in numeric]
    fills = df[numeric].mean().to_dict()
    fills.update({
        c: (df[c].mode().iloc[0] if df[c].notna().any() else 'unknown')
        for c in other
    })
    return df.fillna(value=fills)
