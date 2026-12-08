import pandas as pd
import numpy as np

def f(df):
    import re
    out = df.copy()
    skus = []
    for s in df['desc']:
        m = re.search(r'SKU-(\d+)', s) if isinstance(s, str) else None
        skus.append(m.group(1) if m else None)
    out['sku_num'] = skus
    out['has_sku'] = out['sku_num'].notna()
    return out
