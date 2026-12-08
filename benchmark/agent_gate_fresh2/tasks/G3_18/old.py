import pandas as pd
import numpy as np

def f(df):
    y = df.set_index('month')['y']
    X = (pd.concat([y.shift(i) for i in range(6)], axis=1,
                   keys=['y'] + ['L%s' % i for i in range(1, 6)])
           .dropna())
    return X.reset_index()
