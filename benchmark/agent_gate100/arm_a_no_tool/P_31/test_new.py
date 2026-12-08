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


def _sample(n=300, seed=0):
    rng = np.random.default_rng(seed)
    return pd.DataFrame({
        "g": rng.choice(["a", "b", "c", "d", "e"], size=n),
        "x": rng.normal(size=n),
        "w": rng.normal(size=n),
    })


def test_explicit_values():
    df = pd.DataFrame({"g": ["a", "a", "b"], "x": [1.0, 2.0, 5.0], "w": [10.0, 20.0, 30.0]})
    out = new.f(df)
    assert list(out.columns) == ["g", "tot", "avg_w", "n"]
    row_a = out.set_index("g").loc["a"]
    assert row_a["tot"] == 3.0
    assert row_a["avg_w"] == 15.0
    assert row_a["n"] == 2
    row_b = out.set_index("g").loc["b"]
    assert row_b["tot"] == 5.0
    assert row_b["n"] == 1


def test_matches_old_on_random_data():
    df = _sample()
    pdt.assert_frame_equal(new.f(df), old.f(df), check_dtype=False)


def test_nan_values_match_old():
    df = pd.DataFrame({"g": ["a", "a", "b"], "x": [1.0, None, 4.0], "w": [None, 3.0, 5.0]})
    pdt.assert_frame_equal(new.f(df), old.f(df), check_dtype=False)


def test_one_row_per_group_and_empty_input():
    df = pd.DataFrame({"g": ["x", "y"], "x": [1.0, 2.0], "w": [3.0, 4.0]})
    out = new.f(df)
    assert len(out) == 2
    empty = pd.DataFrame({"g": pd.Series([], dtype=str), "x": pd.Series([], dtype=float), "w": pd.Series([], dtype=float)})
    out_empty = new.f(empty)
    assert len(out_empty) == 0
    assert list(out_empty.columns) == ["g", "tot", "avg_w", "n"]
