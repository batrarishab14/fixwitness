import polars as pl
def f(df):
    lookup = df.filter(pl.col('v') > 5).unique('k').select('k', pl.col('v').alias('v2'))
    return df.join(lookup, on='k', how='inner')
