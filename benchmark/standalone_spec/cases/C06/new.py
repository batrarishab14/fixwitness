import pandas as pd
def f(df):
    return df.query("v > 5 and k == 'a'")
