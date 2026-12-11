import polars as pl
def f(df):
    return df.group_by('k').agg(pl.col('v').fill_null(0).mean().alias('m'))
