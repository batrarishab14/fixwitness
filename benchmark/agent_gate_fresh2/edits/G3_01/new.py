import pandas as pd
import numpy as np

def f(df):
    return (df.copy()
            .sort_values('date')
            .assign(rest=lambda x: x.groupby('team')['date'].diff().dt.days - 1))
