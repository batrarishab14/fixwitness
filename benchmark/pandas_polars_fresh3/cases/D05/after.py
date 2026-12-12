import pandas as pd

def latest(df: pd.DataFrame):
    return df.drop_duplicates('team_id', keep='first')
