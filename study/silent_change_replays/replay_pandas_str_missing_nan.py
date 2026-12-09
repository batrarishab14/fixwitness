"""Replay: value_counts(dropna=False) on a string column with a missing value.
Pandas 3.0 makes NaN the missing marker of the default str dtype, so the key prints as nan, not None.
    uv run --no-project --python 3.12 --with 'pandas==2.3.3' --with numpy python replay_pandas_str_missing_nan.py
    uv run --no-project --python 3.12 --with 'pandas==3.0.6' --with numpy python replay_pandas_str_missing_nan.py
Documented in the pandas 3.0 release notes (missing value sentinel is always NaN for the default string dtype).
"""
import pandas as pd

df = pd.DataFrame({"k": ["a", None, "a"]})
out = df["k"].value_counts(dropna=False).reset_index()
print(pd.__version__, "dtype=", df["k"].dtype, "key=", repr(out["k"].iloc[1]))
