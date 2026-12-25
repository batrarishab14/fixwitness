"""pandas 2.0 whatsnew: groupby sum no longer silently drops non-numeric columns (numeric_only default changed)."""
SCHEMA = {"k": "str", "v": "int", "note": "str"}


def f(df):
    return df.groupby("k").sum().reset_index()
