import pandas as pd
import numpy as np

def f(df):
    return df.assign(
        score_pct=lambda x: x['score'].rank(pct=True),
        score_rank=lambda x: x.groupby('grp')['score'].rank(method='dense', ascending=False))
