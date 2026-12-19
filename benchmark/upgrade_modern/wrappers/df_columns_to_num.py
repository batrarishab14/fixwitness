"""Wrapper for `fixwitness upgrade pandas <this file>:f`. Project: apache/superset.

The project function `df_columns_to_num` is copied verbatim (AST segment, not edited) from superset/common/utils/dataframe_utils.py lines 71-85 at
commit 913ccf266fd669ee0f2c12eac4bbb0c29cd035b6 (default branch HEAD at clone time, 10 Dec 2026). sha256 of the copied text: 5ffffadafe7fb7c703e05cba459c398be676dcec95f65cd265053c3591c28008.
In-place function; the adapter works on a copy and returns it. Columns "n" and "s" are the text columns that the function may convert.
"""
from __future__ import annotations

import hashlib
import json
import pickle
from typing import Any

import pandas as pd

SCHEMA = {"k": "str", "x": "float", "y": "int", "s": "str", "n": "str"}


def df_columns_to_num(df: pd.DataFrame, columns: Collection[str]) -> None:
    """Soft-convert the named object or string columns to numeric, in place."""
    for col, dtype in df.dtypes.items():
        # pandas 3 gives text columns the dedicated ``str`` dtype rather than
        # ``object``, so numeric strings arrive as a ``StringDtype`` column.
        if col in columns and (
            pd.api.types.is_object_dtype(dtype) or isinstance(dtype, pd.StringDtype)
        ):
            # soft-convert a metric column to numeric only if all
            # non-null values look numeric (e.g. ClickHouse returns
            # SUM() results as strings). Leaves truly non-numeric
            # columns unchanged.
            converted = pd.to_numeric(df[col], errors="coerce")
            if converted.notna().eq(df[col].notna()).all():
                df[col] = converted


def f(df):
    out = df.copy()
    df_columns_to_num(out, ["n", "s"])
    return out
