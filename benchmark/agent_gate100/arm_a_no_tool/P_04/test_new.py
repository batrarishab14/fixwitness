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


def _random_df(seed, n=60):
    rng = np.random.default_rng(seed)
    x = rng.normal(size=n)
    x[rng.random(n) < 0.3] = np.nan
    return pd.DataFrame({
        "grp": rng.choice(["a", "b", "c"], size=n),
        "x": x,
    })


def test_matches_old_on_random_data():
    for seed in range(5):
        df = _random_df(seed)
        pdt.assert_frame_equal(new.f(df), old.f(df))


def test_nulls_filled_with_group_mean():
    df = pd.DataFrame({"grp": ["a", "a", "a", "b", "b"],
                       "x": [1.0, np.nan, 3.0, 10.0, np.nan]})
    out = new.f(df)
    assert out["x"].tolist() == [1.0, 2.0, 3.0, 10.0, 10.0]


def test_group_with_all_nan_stays_nan():
    df = pd.DataFrame({"grp": ["a", "a"], "x": [np.nan, np.nan]})
    out = new.f(df)
    assert out["x"].isna().all()


def test_does_not_mutate_input():
    df = _random_df(3)
    before = df.copy()
    new.f(df)
    pdt.assert_frame_equal(df, before)
