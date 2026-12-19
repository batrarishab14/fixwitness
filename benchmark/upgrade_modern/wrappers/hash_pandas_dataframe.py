"""Wrapper for `fixwitness upgrade pandas <this file>:f`. Project: fivetran/great_expectations.

The project function `hash_pandas_dataframe` is copied verbatim (AST segment, not edited) from great_expectations/execution_engine/pandas_execution_engine.py lines 754-763 at
commit a59334170ab671daf0c092e57b781634b3ec646b (default branch HEAD at clone time, 10 Dec 2026). sha256 of the copied text: bf87e815bc281f4ebfb0ba804dbaef8e033fcb812fadf0128ffb43c2444549f4.
Returns an md5 of pd.util.hash_pandas_object. The adapter returns the hash string.
"""
from __future__ import annotations

import hashlib
import json
import pickle
from typing import Any

import pandas as pd

SCHEMA = {"k": "str", "x": "float", "y": "int", "s": "str"}


def hash_pandas_dataframe(df):
    try:
        obj = pd.util.hash_pandas_object(df, index=True).values
    except TypeError:
        # In case of facing unhashable objects (like dict), use pickle
        obj = pickle.dumps(df, pickle.HIGHEST_PROTOCOL)

    # not used for security: this is a batch fingerprint, not a cryptographic digest.
    # usedforsecurity=False lets this run on hosts with FIPS-mode OpenSSL.
    return hashlib.md5(obj, usedforsecurity=False).hexdigest()


def f(df):
    return hash_pandas_dataframe(df)
