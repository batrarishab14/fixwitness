import pandas as pd
import numpy as np

def f(df):
    out = df.copy()
    out['label'] = df.apply(lambda r: f"{r['city']}-{r['zip']}", axis=1)
    out['label'] = out['label'].str.upper()
    return out
