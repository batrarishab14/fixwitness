"""feature-engine public transformer: T()"""
from feature_engine.selection import DropDuplicateFeatures as T
import pandas as pd
SCHEMA = {"a":"int","b":"int"}

def f(df):
    t = T()
    out = t.fit_transform(df)
    return out.reset_index(drop=True)
