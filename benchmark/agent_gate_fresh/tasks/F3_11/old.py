import pandas as pd
import numpy as np

def f(df):
    out = df.copy()
    out['name'] = df['name'].apply(
        lambda s: s.strip().lower().replace(' ', '_') if isinstance(s, str) else s
    )
    out['amount'] = df['amount'].apply(lambda x: round(x, 2) if pd.notna(x) else x)
    out = out[out['name'].apply(lambda s: isinstance(s, str) and len(s) > 0)]
    return out.reset_index(drop=True)
