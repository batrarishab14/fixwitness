"""feature-engine public transformer: T(imputation_method='median', variables=['a','b'])"""
from feature_engine.imputation import MeanMedianImputer as T
import pandas as pd
SCHEMA = {"a":"float","b":"float"}

def f(df):
    t = T(imputation_method='median', variables=['a','b'])
    out = t.fit_transform(df)
    return out.reset_index(drop=True)
