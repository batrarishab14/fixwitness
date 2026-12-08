import importlib.util
import pathlib
import warnings

import numpy as np
import pandas as pd
import pandas.testing as pdt

HERE = pathlib.Path(__file__).resolve().parent


def _load(name):
    spec = importlib.util.spec_from_file_location(name, HERE / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


new = _load("new")


def test_expected_values_including_order_dependence():
    # row 1: b>0 sets a to 0.0 first, so it is no longer NaN and flag stays 0
    df = pd.DataFrame({
        "a": [1.0, np.nan, np.nan, 4.0, np.nan],
        "b": [1, 1, 0, -1, 0],
    })
    expected = pd.DataFrame({
        "a": [0.0, 0.0, np.nan, 4.0, np.nan],
        "b": [1, 1, 0, -1, 0],
        "flag": [0, 0, 1, 0, 1],
    })
    pdt.assert_frame_equal(new.f(df), expected)


def test_no_chained_assignment_warnings():
    df = pd.DataFrame({"a": [1.0, np.nan], "b": [1, 0]})
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        new.f(df)


def test_does_not_mutate_input():
    df = pd.DataFrame({"a": [1.0, np.nan, 3.0], "b": [1, -1, 1]})
    before = df.copy()
    new.f(df)
    pdt.assert_frame_equal(df, before)


def test_empty_frame():
    df = pd.DataFrame({"a": pd.Series([], dtype=float),
                       "b": pd.Series([], dtype=int)})
    out = new.f(df)
    assert list(out.columns) == ["a", "b", "flag"]
    assert len(out) == 0
