import polars as pl
def f(df):
    return df.with_columns((pl.col('v') * 2).alias('a')).with_columns((pl.col('v') + 1).alias('b'))
