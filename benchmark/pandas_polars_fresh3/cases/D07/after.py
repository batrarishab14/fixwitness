import pandas as pd

def share(df: pd.DataFrame):
    return df['pts'] / df['pts'].mean()
