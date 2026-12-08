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


def _random_df(seed, n=100):
    rng = np.random.default_rng(seed)
    return pd.DataFrame({"v": rng.normal(size=n)})


def test_matches_old_on_random_data():
    for seed in range(5):
        df = _random_df(seed)
        pdt.assert_frame_equal(new.f(df), old.f(df))


def test_first_two_are_nan_and_third_is_mean_of_three():
    df = pd.DataFrame({"v": [1.0, 2.0, 6.0, 3.0]})
    out = new.f(df)
    assert out["ma3"].isna().iloc[:2].all()
    assert out["ma3"].iloc[2] == 3.0
    assert out["ma3"].iloc[3] == (2.0 + 6.0 + 3.0) / 3


def test_nan_in_window_propagates_like_old():
    df = pd.DataFrame({"v": [1.0, np.nan, 3.0, 4.0, 5.0]})
    pdt.assert_frame_equal(new.f(df), old.f(df))


def test_does_not_mutate_input():
    df = _random_df(5)
    before = df.copy()
    new.f(df)
    pdt.assert_frame_equal(df, before)
