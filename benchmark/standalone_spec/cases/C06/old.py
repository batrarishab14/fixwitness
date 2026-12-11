import pandas as pd
def f(df):
    return df[(df['v'] > 5) & (df['k'] == 'a')]
