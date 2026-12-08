import pandas as pd
import numpy as np

def f(df):
    out = df.sort_values('date').set_index('date')
    out['ma7'] = out['close'].rolling(7).mean()
    out['ma7_centered'] = out['close'].rolling(7, center=True, min_periods=3).mean()
    out['ewm'] = out['close'].ewm(alpha=0.03).mean()
    out['expanding'] = out['close'].expanding().mean()
    return out.reset_index()
