import pandas as pd


def f(df):
    out = df.copy()
    running = df.groupby('acct')['amt'].cumsum()
    # the old loop let a NaN amount poison the rest of that account's running total
    seen_nan = df['amt'].isna().astype(int).groupby(df['acct']).cummax().astype(bool)
    out['running'] = running.where(~seen_nan.to_numpy()).to_numpy()
    return out
