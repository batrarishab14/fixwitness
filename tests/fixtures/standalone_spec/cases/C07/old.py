import pandas as pd
def f(df):
    return df.groupby('k').agg(total=('v', 'sum')).reset_index()
