import pandas as pd
SCHEMA = {"id": "int", "amount": "float"}
def total(df):
    return df.groupby("id")["amount"].sum().reset_index()
