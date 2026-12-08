import pandas as pd
import numpy as np

def f(df):
    def label(r):
        if r['score'] >= 90:
            return 'A'
        elif r['score'] >= 70 and r['age'] < 30:
            return 'B'
        elif r['score'] >= 70:
            return 'C'
        return 'D'
    out = df.copy()
    out['label'] = out.apply(label, axis=1)
    return out
