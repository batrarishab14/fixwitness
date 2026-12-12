import pandas as pd

def top_score(df: pd.DataFrame, player_id: int):
    r = df.loc[df['player_id'] == player_id, 'pts']
    return int(r.head(1).iloc[0]) if len(r) else None
