import pandas as pd

def count_big(df: pd.DataFrame):
    return int((df['pts'] >= 5).sum())
