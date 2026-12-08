"""feature-engine public transformer: T(capping_method='gaussian', tail='right', fold=1, variables=['a'])"""
from feature_engine.outliers import OutlierTrimmer as T
import pandas as pd
SCHEMA = {"a":"float"}

def f(df):
    t = T(capping_method='gaussian', tail='right', fold=1, variables=['a'])
    out = t.fit_transform(df)
    return out.reset_index(drop=True)
