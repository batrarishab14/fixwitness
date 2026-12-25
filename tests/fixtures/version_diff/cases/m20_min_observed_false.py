"""M20 / pandas #52151: groupby.min with observed=False on categoricals changed between 1.5.3 and 2.1."""
import pandas as pd

SCHEMA = {"cust": "str", "amount": "float"}


def f(df):
    df = df.assign(cust=pd.Categorical(df["cust"].astype("object")))
    return df.groupby("cust", observed=False)["amount"].min()
