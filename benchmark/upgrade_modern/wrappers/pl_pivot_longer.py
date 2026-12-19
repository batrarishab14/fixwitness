"""Wrapper for `fixwitness upgrade polars <this file>:f`. Calls pyjanitor janitor.polars.pivot_longer (project: pyjanitor-devs/pyjanitor, pinned pyjanitor==0.32.87 on both sides, HEAD a7c6f754 at write time 19 Dec 2026). Adapter and arguments are ours, fixed before any run."""
import polars as pl
import janitor.polars  # noqa: F401

SCHEMA = {"k": "str", "x": "float", "y": "float"}


def f(df):
    return df.pivot_longer(index="k", names_to="name", values_to="value")
