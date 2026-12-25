import polars as pl
def f(df):
    return df.group_by('k').agg(pl.col('v').mean().alias('m'))
