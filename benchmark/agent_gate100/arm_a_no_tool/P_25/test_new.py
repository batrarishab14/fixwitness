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
        "g": ["a", "a", "a", "b", "b", "a"],
        "v": [np.nan, 1.0, np.nan, np.nan, 2.0, 3.0],
    })


def test_matches_old():
    df = _frame()
    pd.testing.assert_frame_equal(new.f(df), old.f(df))


def test_w_uses_forward_filled_v():
    # Old code: w is bfill of the already ffilled v, so the leading NaN gets 1.0.
    df = pd.DataFrame({"g": ["a", "a", "a"], "v": [np.nan, 1.0, np.nan]})
    out = new.f(df)
    assert np.isnan(out["v"].iloc[0])
    assert out["v"].iloc[1:].tolist() == [1.0, 1.0]
    assert out["w"].tolist() == [1.0, 1.0, 1.0]


def test_groups_do_not_leak():
    out = new.f(_frame())
    b = out[out["g"] == "b"]
    assert np.isnan(b["v"].iloc[0])
    assert b["v"].iloc[1] == 2.0
    assert b["w"].tolist() == [2.0, 2.0]


def test_input_not_mutated():
    df = _frame()
    before = df.copy()
    new.f(df)
    pd.testing.assert_frame_equal(df, before)
