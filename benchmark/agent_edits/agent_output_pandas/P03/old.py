import pandas as pd


def f(df):
    rows = []
    for _, r in df.iterrows():
        if r["amount"] > 0:
            rows.append(r)
    return pd.DataFrame(rows)
