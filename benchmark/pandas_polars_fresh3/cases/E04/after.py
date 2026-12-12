import pandas as pd

def spread(df: pd.DataFrame):
    g = df.groupby('team_id')['pts']
    return g.agg(lambda s: s.max() - s.min()).reset_index()
