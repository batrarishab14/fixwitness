import pandas as pd

def avg_pts(df: pd.DataFrame):
    return df.groupby('player_id', as_index=False)['pts'].agg('mean')
