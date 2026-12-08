import pandas as pd
import numpy as np

def f(df):
    cols = ['origin_city', 'dest_city']
    out = df.copy()
    city = df[cols].apply(lambda x: x.str.extract(r"(.*), \w{2}", expand=False))
    out[cols] = city
    return out
