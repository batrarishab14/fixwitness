import importlib.util
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent


def _load(name):
    spec = importlib.util.spec_from_file_location(name, HERE / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


new = _load("new")
old = _load("old")


def _frame():
    return pd.DataFrame({
        "s": ["2024-01-15", "Jan 16 2024", "not a date", None, "2024-02-29"],
        "v": [1, 2, 3, 4, 5],
    })


def test_matches_old():
    df = _frame()
    pd.testing.assert_frame_equal(new.f(df), old.f(df))


def test_parsed_values():
    out = new.f(_frame())
    assert out["d"].iloc[0] == pd.Timestamp("2024-01-15")
    assert out["d"].iloc[1] == pd.Timestamp("2024-01-16")
    assert out["d"].iloc[4] == pd.Timestamp("2024-02-29")


def test_invalid_and_missing_are_nat():
    out = new.f(_frame())
    assert pd.isna(out["d"].iloc[2])
    assert pd.isna(out["d"].iloc[3])


def test_dtype_is_datetime():
    out = new.f(_frame())
    assert pd.api.types.is_datetime64_any_dtype(out["d"])


def test_input_not_mutated_and_columns_kept():
    df = _frame()
    before = df.copy()
    out = new.f(df)
    assert list(out.columns) == ["s", "v", "d"]
    pd.testing.assert_frame_equal(df, before)
