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
    return pd.DataFrame({"v": [1.0, 3.0, np.nan, 6.0, 10.0]})


def test_matches_old():
    df = _frame()
    pd.testing.assert_frame_equal(new.f(df), old.f(df))


def test_values():
    out = new.f(_frame())
    assert np.isnan(out["delta"].iloc[0])
    assert out["delta"].iloc[1] == 2.0
    assert np.isnan(out["delta"].iloc[2])
    assert np.isnan(out["delta"].iloc[3])
    assert out["delta"].iloc[4] == 4.0


def test_first_row_nan_and_length():
    out = new.f(_frame())
    assert len(out) == 5
    assert pd.isna(out["delta"].iloc[0])


def test_input_not_mutated():
    df = _frame()
    before = df.copy()
    new.f(df)
    pd.testing.assert_frame_equal(df, before)
