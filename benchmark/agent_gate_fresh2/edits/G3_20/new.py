import pandas as pd
import numpy as np

def f(df):
    cols = ['origin_city', 'dest_city']
    return df.assign(**{c: df[c].str.extract(r"(.*), \w{2}", expand=False)
                        for c in cols})
