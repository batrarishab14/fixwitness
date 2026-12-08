import pandas as pd
import numpy as np

def f(df):
    df = df.copy()
    def converter(col):
        timepart = (col.astype(str)
                       .str.replace(r'\.0$', '', regex=True)
                       .str.pad(4, fillchar='0'))
        return pd.to_datetime(df['fl_date'] + ' ' +
                              timepart.str.slice(0, 2) + ':' +
                              timepart.str.slice(2, 4),
                              errors='coerce')
    df[['dep_time', 'arr_time']] = df[['dep_time', 'arr_time']].apply(converter)
    return df
