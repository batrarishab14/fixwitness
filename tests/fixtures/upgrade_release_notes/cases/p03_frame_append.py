"""pandas 2.0 whatsnew: DataFrame.append was removed."""
SCHEMA = {"k": "str", "v": "int"}


def f(df):
    return df.append(df, ignore_index=True)
