import pandas as pd
def f(df):
    return df.groupby('k')['v'].sum().reset_index(name='total')
