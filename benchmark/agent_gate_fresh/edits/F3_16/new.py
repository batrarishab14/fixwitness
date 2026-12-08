import pandas as pd
import numpy as np

def f(df):
    city = df['city']
    top = city.value_counts().index[:3]
    out = df.copy()
    out['city_group'] = city.where(city.isin(top), 'other').where(city.notna(), None)
    return out
