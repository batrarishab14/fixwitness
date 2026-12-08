import pandas as pd
import numpy as np

def _hhmm_to_datetime(fl_date, col):
    timepart = (col.astype(str)
                   .str.replace(r'\.0$', '', regex=True)
                   .str.pad(4, fillchar='0'))
    return pd.to_datetime(fl_date + ' ' +
                          timepart.str.slice(0, 2) + ':' +
                          timepart.str.slice(2, 4),
                          errors='coerce')

def f(df):
    return df.assign(**{c: _hhmm_to_datetime(df['fl_date'], df[c])
                        for c in ['dep_time', 'arr_time']})
