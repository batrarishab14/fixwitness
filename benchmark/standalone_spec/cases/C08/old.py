import pandas as pd
def f(df):
    return df.assign(a=df['v'] * 2, b=df['v'] + 1)
