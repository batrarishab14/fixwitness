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
        "g": ["b", "a", "a", "b", "c", "a", "b"],
        "v": [1.0, 5.0, 5.0, 3.0, 2.0, np.nan, 3.0],
        "w": [10, 20, 30, 40, 50, 60, 70],
    })


def test_matches_old_values():
    # old.py (pandas 3) returns only v and w: groupby.apply excludes the group key.
    # new.py keeps g as the group key; the v and w values must still agree.
    df = _frame()
    new_out = new.f(df)
    old_out = old.f(df)
    assert list(old_out.columns) == ["v", "w"]
    pd.testing.assert_frame_equal(
        new_out[["v", "w"]].reset_index(drop=True),
        old_out.reset_index(drop=True),
        check_dtype=False,
    )


def test_max_row_per_group():
    out = new.f(_frame())
    assert out["g"].tolist() == ["a", "b", "c"]
    assert out["v"].tolist() == [5.0, 3.0, 2.0]


def test_ties_pick_first_occurrence():
    # group a has v=5 at w=20 and w=30; first occurrence (w=20) is kept
    out = new.f(_frame())
    assert out.loc[out["g"] == "a", "w"].tolist() == [20]
    # group b has v=3 at w=40 and w=70; first occurrence (w=40) is kept
    assert out.loc[out["g"] == "b", "w"].tolist() == [40]


def test_nan_group_key_dropped():
    df = _frame()
    df.loc[0, "g"] = np.nan
    out = new.f(df)
    assert out["g"].notna().all()
    assert out["g"].tolist() == ["a", "b", "c"]


def test_one_row_per_group_and_index_reset():
    out = new.f(_frame())
    assert out["g"].is_unique
    assert list(out.index) == list(range(len(out)))
