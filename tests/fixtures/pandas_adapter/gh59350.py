"""The reporter's function, unchanged. fixwitness is given only the schema, not the bug."""
import pandas as pd


def resample_sum(df):
    return df.groupby("group").resample("1min", on="datetime").agg({"value": "sum"})
