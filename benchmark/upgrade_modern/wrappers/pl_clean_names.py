"""Wrapper for `fixwitness upgrade polars <this file>:f`. Calls pyjanitor janitor.polars.clean_names (project: pyjanitor-devs/pyjanitor, pinned pyjanitor==0.32.87 on both sides, HEAD a7c6f754 at write time 19 Dec 2026). Adapter and arguments are ours, fixed before any run."""
import polars as pl
import janitor.polars  # noqa: F401

SCHEMA = {"First Name": "str", "Total Amount": "float", "Qty (n)": "int", "Café": "str"}


def f(df):
    return df.clean_names()
