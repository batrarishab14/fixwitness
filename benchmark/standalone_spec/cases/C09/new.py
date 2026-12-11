import polars as pl
def f(df):
    return df.filter((pl.col('v') > 5) & (pl.col('k') == 'a'))
