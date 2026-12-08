"""feature-engine public transformer: T(variables=['a','b'], func=['sum','mean','std'])"""
from feature_engine.creation import MathFeatures as T
import pandas as pd
SCHEMA = {"a":"float","b":"float"}

def f(df):
    t = T(variables=['a','b'], func=['sum','mean','std'])
    out = t.fit_transform(df)
    return out.reset_index(drop=True)
