import pandas as pd

def total(df: pd.DataFrame):
    return df.groupby('team_id', as_index=False)['pts'].agg('sum').assign(pts=lambda d: d['pts'].clip(upper=20))
