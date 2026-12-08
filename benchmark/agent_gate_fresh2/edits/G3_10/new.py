import pandas as pd
import numpy as np

def f(df):
    return (df.sort_values('date')
            .set_index('date')
            .assign(ma7=lambda x: x['close'].rolling(7).mean(),
                    ma7_centered=lambda x: x['close'].rolling(7, center=True, min_periods=3).mean(),
                    ewm=lambda x: x['close'].ewm(alpha=0.03).mean(),
                    expanding=lambda x: x['close'].expanding().mean())
            .reset_index())
