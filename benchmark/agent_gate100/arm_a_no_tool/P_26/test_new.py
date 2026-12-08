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
        "age": [-1.0, 0.0, 17.5, 18.0, 40.0, 64.9, 65.0, 90.0, np.nan, np.inf],
    })


def test_matches_old():
    df = _frame()
    pd.testing.assert_frame_equal(new.f(df), old.f(df))


def test_boundaries():
    df = pd.DataFrame({"age": [17.999, 18.0, 64.999, 65.0]})
    out = new.f(df)
    assert out["band"].tolist() == ["minor", "adult", "adult", "senior"]


def test_nan_matches_old_senior():
    df = pd.DataFrame({"age": [np.nan]})
    assert new.f(df)["band"].tolist() == old.f(df)["band"].tolist() == ["senior"]


def test_band_values_are_labels():
    out = new.f(_frame())
    assert set(out["band"]) <= {"minor", "adult", "senior"}


def test_input_not_mutated():
    df = _frame()
    before = df.copy()
    new.f(df)
    pd.testing.assert_frame_equal(df, before)
