import pandas as pd
import numpy as np

def f(df):
    out = pd.DataFrame(columns=df.columns)
    for _, r in df.iterrows():
        if r['a'] % 2 == 0:
            out = pd.concat([out, r.to_frame().T], ignore_index=True)
    return out
