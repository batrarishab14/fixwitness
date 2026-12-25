import polars as pl
def f(df):
    return df.filter(pl.col('v') > 5).filter(pl.col('k') == 'a')
