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
        "a": [2, 1, 2, 1, 2, 1, 3],
        "b": [1.0, 5.0, 1.0, 5.0, np.nan, 2.0, 0.0],
        "id": list(range(7)),
    })


def test_matches_old():
    df = _frame()
    pd.testing.assert_frame_equal(new.f(df), old.f(df))


def test_sorted_a_asc_b_desc():
    out = new.f(_frame())
    assert out["a"].is_monotonic_increasing
    for _, grp in out.groupby("a"):
        vals = grp["b"].dropna().tolist()
        assert vals == sorted(vals, reverse=True)


def test_ties_keep_original_order():
    out = new.f(_frame())
    tie = out[(out["a"] == 1) & (out["b"] == 5.0)]
    assert tie["id"].tolist() == [1, 3]
    tie2 = out[(out["a"] == 2) & (out["b"] == 1.0)]
    assert tie2["id"].tolist() == [0, 2]


def test_nan_last_within_group():
    out = new.f(_frame())
    a2 = out[out["a"] == 2]
    assert a2["id"].tolist() == [0, 2, 4]
    assert np.isnan(a2["b"].iloc[-1])


def test_index_reset():
    out = new.f(_frame())
    assert list(out.index) == list(range(len(out)))
