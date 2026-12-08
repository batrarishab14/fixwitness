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
        "name": ["abc", "xab", "cdx", "cd", "ABC", "", None, "ab", "bcd", np.nan],
        "v": list(range(10)),
    })


def test_matches_old():
    df = _frame()
    pd.testing.assert_frame_equal(new.f(df), old.f(df))


def test_selected_names():
    out = new.f(_frame())
    assert out["name"].tolist() == ["abc", "cdx", "cd", "ab"]


def test_original_index_kept():
    out = new.f(_frame())
    assert list(out.index) == [0, 2, 3, 7]


def test_missing_and_empty_not_selected():
    df = pd.DataFrame({"name": [None, np.nan, ""], "v": [1, 2, 3]})
    out = new.f(df)
    assert len(out) == 0
    assert list(out.columns) == ["name", "v"]
