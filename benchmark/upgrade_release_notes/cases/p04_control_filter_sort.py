"""control: nothing here changed between the two releases."""
SCHEMA = {"k": "str", "v": "int"}


def f(df):
    return df[df["v"] > 0].sort_values(["v", "k"], kind="stable").reset_index(drop=True)
