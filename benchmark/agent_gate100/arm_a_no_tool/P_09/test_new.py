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


def _random_df(seed, n=300):
    rng = np.random.default_rng(seed)
    return pd.DataFrame({
        "region": rng.choice(["north", "south", "east"], size=n),
        "prod": rng.choice(["a", "b", "c", "d"], size=n),
        "sales": rng.uniform(0, 50, size=n),
    })


def test_matches_old_on_random_data():
    for seed in range(5):
        df = _random_df(seed)
        pdt.assert_frame_equal(new.f(df), old.f(df))


def test_missing_combinations_filled_with_zero():
    df = pd.DataFrame({
        "region": ["north", "north", "south"],
        "prod": ["a", "b", "a"],
        "sales": [1.0, 2.0, 3.0],
    })
    out = new.f(df)
    assert out.loc["south", "b"] == 0
    assert out.loc["north", "a"] == 1.0
    assert out.index.name == "region"
    assert out.columns.name == "prod"
    pdt.assert_frame_equal(out, old.f(df))


def test_does_not_mutate_input():
    df = _random_df(6)
    before = df.copy()
    new.f(df)
    pdt.assert_frame_equal(df, before)
