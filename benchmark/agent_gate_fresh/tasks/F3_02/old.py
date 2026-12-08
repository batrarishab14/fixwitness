import pandas as pd
import numpy as np

def f(df):
    out = df.copy()
    out['colour'] = out['colour'].fillna('none')
    counts = {}
    for c in out['colour']:
        counts[c] = counts.get(c, 0) + 1
    out['colour_count'] = [counts.get(c, 0) for c in out['colour']]
    out['share'] = out['colour_count'] / len(out)
    return out
