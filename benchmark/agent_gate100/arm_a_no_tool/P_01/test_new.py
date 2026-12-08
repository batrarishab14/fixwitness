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
    return pd.DataFrame({
        "grp": rng.choice(["a", "b", "c", "d"], size=n),
        "val": rng.normal(10, 5, size=n),
    })


def test_matches_old_on_random_data():
    for seed in range(5):
        df = _random_df(seed)
        pdt.assert_frame_equal(new.f(df), old.f(df))


def test_shares_sum_to_one_per_group():
    out = new.f(_random_df(1))
    sums = out.groupby("grp")["share"].sum()
    np.testing.assert_allclose(sums.to_numpy(), 1.0)


def test_nan_group_gets_zero_share_like_old():
    df = pd.DataFrame({"grp": ["a", None, "a", "b"], "val": [1.0, 5.0, 3.0, 2.0]})
    out = new.f(df)
    pdt.assert_frame_equal(out, old.f(df))
    assert out.loc[1, "share"] == 0.0


def test_does_not_mutate_input():
    df = _random_df(2)
    before = df.copy()
    new.f(df)
    pdt.assert_frame_equal(df, before)


def test_empty_frame_keeps_columns():
    df = pd.DataFrame({"grp": pd.Series([], dtype=object),
                       "val": pd.Series([], dtype=float)})
    out = new.f(df)
    assert list(out.columns) == ["grp", "val", "share"]
    assert len(out) == 0
