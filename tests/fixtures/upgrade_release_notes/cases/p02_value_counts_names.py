"""pandas 2.0 whatsnew: value_counts result is named "count" and its index takes the column's name."""
SCHEMA = {"k": "str"}


def f(df):
    return df["k"].value_counts().reset_index()
