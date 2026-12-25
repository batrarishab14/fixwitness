"""control."""
SCHEMA = {"k": "str", "v": "int"}


def f(df):
    return df.groupby("k", dropna=False)["v"].count().reset_index(name="n")
