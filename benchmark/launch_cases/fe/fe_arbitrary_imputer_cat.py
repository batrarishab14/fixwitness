"""feature-engine public transformer: T(variables=['a'], fill_value='X', imputation_method='frequent')"""
from feature_engine.imputation import CategoricalImputer as T
import pandas as pd
SCHEMA = {"a":"str","b":"float"}

def f(df):
    t = T(variables=['a'], fill_value='X', imputation_method='frequent')
    out = t.fit_transform(df)
    return out.reset_index(drop=True)
