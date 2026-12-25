"""Polars 0.20.0 release notes: value_counts names its count column "count" (was "counts")."""
import polars as pl
SCHEMA = {"k": "str"}


def f(df):
    return df["k"].value_counts()
