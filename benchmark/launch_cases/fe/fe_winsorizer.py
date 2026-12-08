"""feature-engine public transformer: T(capping_method='iqr', tail='both', fold=1.5, variables=['a'])"""
from feature_engine.outliers import Winsorizer as T
import pandas as pd
SCHEMA = {"a":"float"}

def f(df):
    t = T(capping_method='iqr', tail='both', fold=1.5, variables=['a'])
    out = t.fit_transform(df)
    return out.reset_index(drop=True)
