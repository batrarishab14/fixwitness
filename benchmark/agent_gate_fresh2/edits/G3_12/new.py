import pandas as pd
import numpy as np

def f(df):
    return (df.assign(weekday=lambda x: x['date'].dt.weekday)
            .drop(columns='date')
            .groupby('weekday')
            .agg('sum'))
