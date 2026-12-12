import pandas as pd

def pick(df: pd.DataFrame, team_id: int):
    return df.loc[df['team_id'] == team_id, 'pts'].sum()
