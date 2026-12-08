"""feature-engine public transformer: T(variables=['a'], tol=0.2, n_categories=1, ignore_format=True)"""
from feature_engine.encoding import RareLabelEncoder as T
import pandas as pd
SCHEMA = {"a":"str","b":"float"}

def f(df):
    t = T(variables=['a'], tol=0.2, n_categories=1, ignore_format=True)
    out = t.fit_transform(df)
    return out.reset_index(drop=True)
