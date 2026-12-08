import importlib.util
import pathlib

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
old = _load("old")


def _random_df(seed, n=200):
    rng = np.random.default_rng(seed)
    return pd.DataFrame({
        "a": rng.integers(0, 7, size=n),
        "b": rng.choice(["x", "y", "z"], size=n),
        "c": rng.random(n),
    })


def test_matches_old_on_random_data():
    for seed in range(5):
        df = _random_df(seed)
        pdt.assert_frame_equal(new.f(df), old.f(df))


def test_precedence_and_binds_tighter_than_or():
    df = pd.DataFrame({
        "a": [4, 2, 4, 1],
        "b": ["x", "x", "y", "y"],
        "c": [0.9, 0.1, 0.1, 0.9],
    })
    # expected: (a>3 & b=='x') | c<0.5 -> rows 0 and 1 (row 2 has c<0.5 too)
    out = new.f(df)
    assert out.index.tolist() == [0, 1, 2]


def test_nan_in_c_not_selected_like_old():
    df = pd.DataFrame({"a": [1, 5], "b": ["y", "x"], "c": [np.nan, np.nan]})
    pdt.assert_frame_equal(new.f(df), old.f(df))


def test_does_not_mutate_input():
    df = _random_df(8)
    before = df.copy()
    new.f(df)
    pdt.assert_frame_equal(df, before)
