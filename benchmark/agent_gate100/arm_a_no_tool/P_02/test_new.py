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


def _random_df(seed, n=80):
    rng = np.random.default_rng(seed)
    return pd.DataFrame({
        "price": rng.uniform(1, 100, size=n),
        "qty": rng.integers(0, 10, size=n),
        "region": rng.choice(["EU", "US", "APAC"], size=n),
    })


def test_matches_old_on_random_data():
    for seed in range(5):
        df = _random_df(seed)
        pdt.assert_frame_equal(new.f(df), old.f(df))


def test_eu_rows_get_20_percent_uplift():
    df = pd.DataFrame({"price": [10.0, 10.0], "qty": [2, 2],
                       "region": ["EU", "US"]})
    out = new.f(df)
    assert out["total"].tolist() == [24.0, 20.0]
    assert out["total"].dtype == float


def test_null_region_is_not_eu_like_old():
    df = pd.DataFrame({"price": [5.0], "qty": [3], "region": [None]})
    pdt.assert_frame_equal(new.f(df), old.f(df))


def test_does_not_mutate_input():
    df = _random_df(9)
    before = df.copy()
    new.f(df)
    pdt.assert_frame_equal(df, before)


def test_empty_frame():
    df = pd.DataFrame({"price": pd.Series([], dtype=float),
                       "qty": pd.Series([], dtype=int),
                       "region": pd.Series([], dtype=object)})
    out = new.f(df)
    assert list(out.columns) == ["price", "qty", "region", "total"]
    assert len(out) == 0
