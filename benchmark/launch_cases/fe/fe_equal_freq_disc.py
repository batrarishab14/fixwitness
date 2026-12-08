"""feature-engine public transformer: T(q=3, variables=['a'])"""
from feature_engine.discretisation import EqualFrequencyDiscretiser as T
import pandas as pd
SCHEMA = {"a":"float"}

def f(df):
    t = T(q=3, variables=['a'])
    out = t.fit_transform(df)
    return out.reset_index(drop=True)
