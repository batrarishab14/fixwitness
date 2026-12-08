import importlib.util
from pathlib import Path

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
        "k": [3, 1, 2, 1, 3, 2],
        "a": [0.5, 1.5, 2.5, 3.5, 4.5, 5.5],
        "b": ["x", "y", "z", "w", "v", "u"],
    })


def test_matches_old_when_no_nulls():
    df = _frame()
    pd.testing.assert_frame_equal(new.f(df), old.f(df))


def test_keys_unique():
    out = new.f(_frame())
    assert out["k"].is_unique
    assert set(out["k"]) == {1, 2, 3}


def test_keeps_first_occurrence():
    out = new.f(_frame()).set_index("k")
    assert out.loc[1, "b"] == "y"
    assert out.loc[3, "b"] == "x"


def test_columns_and_index_preserved():
    out = new.f(_frame())
    assert list(out.columns) == ["k", "a", "b"]
    assert list(out.index) == list(range(len(out)))


def test_input_not_mutated():
    df = _frame()
    before = df.copy()
    new.f(df)
    pd.testing.assert_frame_equal(df, before)


def test_empty_frame():
    df = pd.DataFrame({
        "k": pd.Series([], dtype=int),
        "a": pd.Series([], dtype=float),
        "b": pd.Series([], dtype=object),
    })
    out = new.f(df)
    assert len(out) == 0
    assert list(out.columns) == ["k", "a", "b"]
