import pandas as pd
def f(df):
    return df.sort_values('ts').drop_duplicates('id', keep='first')
