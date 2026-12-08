import pandas as pd
import numpy as np

def f(df):
    out = df.copy()
    out['score_pct'] = out['score'].rank(pct=True)
    out['score_rank'] = out.groupby('grp')['score'].rank(method='dense', ascending=False)
    return out
