import pandas as pd

def spread(df: pd.DataFrame):
    g = df.groupby('team_id')['pts']
    return (g.max() - g.min()).reset_index()
