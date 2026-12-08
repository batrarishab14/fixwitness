import pandas as pd


def f(df):
    return df.query('amount > 10 and cust != "x"')
