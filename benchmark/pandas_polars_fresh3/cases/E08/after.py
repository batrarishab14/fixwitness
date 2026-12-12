import pandas as pd

def latest(df: pd.DataFrame):
    return df.iloc[::-1].drop_duplicates('team_id', keep='first').iloc[::-1]
