from __future__ import annotations
import numpy as np
import pandas as pd
def active_users(users: pd.DataFrame, events: pd.DataFrame) -> pd.DataFrame:
    return users.merge(events[['user_id', 'n']], on='user_id', how='inner')
