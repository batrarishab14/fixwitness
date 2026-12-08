import pandas as pd
import numpy as np

def f(df):
    return df.assign(
        share=lambda x: x['cat'].map(x['cat'].value_counts(normalize=True))
                                .fillna(0.0)
                                .astype(float))
