"""feature-engine public transformer: T(variables=['a'])"""
from feature_engine.transformation import LogTransformer as T
import pandas as pd
SCHEMA = {"a":"float"}

def f(df):
    t = T(variables=['a'])
    out = t.fit_transform(df)
    return out.reset_index(drop=True)
