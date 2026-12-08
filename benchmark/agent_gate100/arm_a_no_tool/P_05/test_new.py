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
        "score": rng.uniform(0, 100, size=n).round(1),
        "age": rng.integers(18, 80, size=n),
    })


def test_matches_old_on_random_data():
    for seed in range(5):
        df = _random_df(seed)
        pdt.assert_frame_equal(new.f(df), old.f(df))


def test_boundaries():
    df = pd.DataFrame({
        "score": [90.0, 89.9, 70.0, 70.0, 69.9, 95.0, 75.0],
        "age":   [50,   50,   29,   30,   10,   29,   30],
    })
    out = new.f(df)
    assert out["label"].tolist() == ["A", "C", "B", "C", "D", "A", "C"]


def test_nan_score_gets_d_like_old():
    df = pd.DataFrame({"score": [np.nan, 80.0], "age": [20, 20]})
    pdt.assert_frame_equal(new.f(df), old.f(df))


def test_does_not_mutate_input():
    df = _random_df(4)
    before = df.copy()
    new.f(df)
    pdt.assert_frame_equal(df, before)
