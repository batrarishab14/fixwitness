"""feature-engine public transformer: T()"""
from feature_engine.imputation import DropMissingData as T
import pandas as pd
SCHEMA = {"a":"float","b":"float"}

def f(df):
    t = T()
    out = t.fit_transform(df)
    return out.reset_index(drop=True)
