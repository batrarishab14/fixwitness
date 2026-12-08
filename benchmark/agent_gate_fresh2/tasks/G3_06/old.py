import pandas as pd
import numpy as np

def f(df):
    flights = (df[['fl_date', 'tail_num', 'dep_time', 'dep_delay']]
               .dropna()
               .sort_values('dep_time')
               .loc[lambda x: x.dep_delay < 500]
               .assign(turn=lambda x: x.groupby(['fl_date', 'tail_num'])
                                       .dep_time
                                       .transform('rank')
                                       .astype(int)))
    return flights
