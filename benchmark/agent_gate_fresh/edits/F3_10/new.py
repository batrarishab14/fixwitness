import pandas as pd
import numpy as np

def f(df):
    out = df.copy()
    out['sku_num'] = df['desc'].astype(object).str.extract(r'SKU-(\d+)', expand=False)
    out['has_sku'] = out['sku_num'].notna()
    return out
