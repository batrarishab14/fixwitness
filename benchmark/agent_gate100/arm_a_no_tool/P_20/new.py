import pandas as pd


def f(df):
    # nlargest drops NaN values, so filter them out before taking the top 2 per group
    s = df[df['v'].notna()].sort_values(['g', 'v'], ascending=[True, False])
    return s.groupby('g').head(2)
