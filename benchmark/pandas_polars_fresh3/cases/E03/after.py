import pandas as pd

def total(df: pd.DataFrame):
    return df.groupby('team_id', as_index=False).agg(pts=('pts', 'sum'))
