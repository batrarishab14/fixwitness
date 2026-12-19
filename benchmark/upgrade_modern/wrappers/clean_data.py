"""Wrapper for `fixwitness upgrade pandas <this file>:f`. Project: Avaiga/taipy.

The project function `clean_data` is copied verbatim (AST segment, not edited) from taipy/templates/sdm/{{cookiecutter.__root_folder}}/algos/algos.py lines 13-15 at
commit 5bcb5749521f9ddcc725c009aca00a88ff724e87 (default branch HEAD at clone time, 10 Dec 2026). sha256 of the copied text: 55d7664ea767d9369bc5834d85c3fef4005cdad92788f577efa9e9fa968ebcf1.
Template function from the cookiecutter SDM example. replacement_type is fixed at 0 by the adapter (our choice, fixed before any run).
"""
from __future__ import annotations

import hashlib
import json
import pickle
from typing import Any

import pandas as pd

SCHEMA = {"k": "str", "x": "float", "y": "int", "s": "str"}


def clean_data(df, replacement_type):
    df = df.fillna(replacement_type)
    return df


def f(df):
    return clean_data(df, 0)
