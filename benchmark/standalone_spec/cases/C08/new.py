import pandas as pd
def f(df):
    out = df.assign(a=df['v'] * 2)
    return out.assign(b=df['v'] + 1)
