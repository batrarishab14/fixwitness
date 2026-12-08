import importlib.util
from pathlib import Path

import numpy as np
import pandas as pd
import pandas.testing as pdt

HERE = Path(__file__).resolve().parent


def _load(name, filename):
    spec = importlib.util.spec_from_file_location(name, HERE / filename)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


new = _load("new_mod", "new.py")
old = _load("old_mod", "old.py")


def test_explicit_rows_kept_in_order_with_index():
    df = pd.DataFrame({"k": ["a", "b", "a", "c", "b", "d"], "v": [1, 2, 3, 4, 5, 6]})
    out = new.f(df)
    assert out["v"].tolist() == [1, 2, 3, 5]
    assert out.index.tolist() == [0, 1, 2, 4]
    assert list(out.columns) == ["k", "v"]


def test_matches_old_on_random_data():
    rng = np.random.default_rng(1)
    df = pd.DataFrame({
        "k": rng.choice(["a", "b", "c", "d", "e", "f"], size=400),
        "v": rng.integers(0, 100, size=400),
    })
    pdt.assert_frame_equal(new.f(df), old.f(df))


def test_missing_keys_dropped_like_groupby_filter():
    df = pd.DataFrame({"k": ["a", None, "a", None, "b"], "v": [1, 2, 3, 4, 5]})
    pdt.assert_frame_equal(new.f(df), old.f(df))
    assert new.f(df)["v"].tolist() == [1, 3]


def test_no_duplicates_gives_empty_and_empty_input():
    df = pd.DataFrame({"k": ["a", "b", "c"], "v": [1, 2, 3]})
    assert len(new.f(df)) == 0
    empty = pd.DataFrame({"k": pd.Series([], dtype=str), "v": pd.Series([], dtype=int)})
    assert len(new.f(empty)) == 0
