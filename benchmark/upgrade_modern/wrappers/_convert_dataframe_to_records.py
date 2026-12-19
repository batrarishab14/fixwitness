"""Wrapper for `fixwitness upgrade pandas <this file>:f`. Project: apache/airflow.

The project function `_convert_dataframe_to_records` is copied verbatim (AST segment, not edited) from providers/influxdb/src/airflow/providers/influxdb/utils.py lines 28-30 at
commit 723e256429c69eefb61bbcbfbfb8a471b0238485 (default branch HEAD at clone time, 10 Dec 2026). sha256 of the copied text: 7f4d37fe62b5467ad646b9080cc06ac679cc2f5a1344a2bd32891cd39bc23e8b.
Pure pandas: DataFrame to JSON records. The adapter only passes df through.
"""
from __future__ import annotations

import hashlib
import json
import pickle
from typing import Any

import pandas as pd

SCHEMA = {"k": "str", "x": "float", "y": "int", "s": "str"}


def _convert_dataframe_to_records(dataframe: pd.DataFrame) -> list[dict[str, Any]]:
    """Convert a query result DataFrame into a JSON-serializable list of dictionaries."""
    return json.loads(dataframe.to_json(orient="records", date_format="iso"))


def f(df):
    return _convert_dataframe_to_records(df)
