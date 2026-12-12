import pandas as pd

def share(df: pd.DataFrame):
    return df['pts'].div(df['pts'].sum())
