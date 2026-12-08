"""feature-engine public transformer: T(tol=0.9, missing_values='ignore')"""
from feature_engine.selection import DropConstantFeatures as T
import pandas as pd
SCHEMA = {"a":"int","b":"int"}

def f(df):
    t = T(tol=0.9, missing_values='ignore')
    out = t.fit_transform(df)
    return out.reset_index(drop=True)
