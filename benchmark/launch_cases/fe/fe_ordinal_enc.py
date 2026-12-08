"""feature-engine public transformer: T(variables=['a'], encoding_method='ordered', ignore_format=True)"""
from feature_engine.encoding import OrdinalEncoder as T
import pandas as pd
SCHEMA = {"a":"str","b":"float"}

def f(df):
    t = T(variables=['a'], encoding_method='ordered', ignore_format=True)
    out = t.fit_transform(df)
    return out.reset_index(drop=True)
