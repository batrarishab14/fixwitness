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
        "id": [1, 2, 3],
        "q1": [1.0, 2.0, 3.0],
        "q2": [4.0, 5.0, 6.0],
        "q3": [7.0, 8.0, 9.0],
        "extra": ["a", "b", "c"],
    })


def test_matches_old():
    df = _frame()
    pd.testing.assert_frame_equal(new.f(df), old.f(df))


def test_long_shape_and_columns():
    out = new.f(_frame())
    assert len(out) == 9
    assert list(out.columns) == ["id", "value", "quarter"]
    assert list(out.index) == list(range(9))


def test_values_per_quarter():
    out = new.f(_frame())
    q2 = out[out["quarter"] == "q2"]
    assert q2["value"].tolist() == [4.0, 5.0, 6.0]
    assert q2["id"].tolist() == [1, 2, 3]


def test_nan_values_kept():
    df = _frame()
    df.loc[1, "q2"] = np.nan
    out = new.f(df)
    row = out[(out["quarter"] == "q2") & (out["id"] == 2)]
    assert row["value"].isna().all()


def test_empty_frame():
    df = pd.DataFrame({
        "id": pd.Series([], dtype=int),
        "q1": pd.Series([], dtype=float),
        "q2": pd.Series([], dtype=float),
        "q3": pd.Series([], dtype=float),
    })
    out = new.f(df)
    assert len(out) == 0
    assert list(out.columns) == ["id", "value", "quarter"]
