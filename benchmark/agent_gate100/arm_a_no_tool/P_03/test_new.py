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


def _random_df(seed, n=50):
    rng = np.random.default_rng(seed)
    # unique timestamps so the "latest" row per id is unambiguous
    ts = pd.Timestamp("2024-01-01") + pd.to_timedelta(
        rng.permutation(n), unit="h")
    return pd.DataFrame({
        "id": rng.integers(0, 8, size=n),
        "ts": ts,
        "val": rng.normal(size=n),
    })


def test_matches_old_on_random_data():
    for seed in range(5):
        df = _random_df(seed)
        pdt.assert_frame_equal(new.f(df), old.f(df))


def test_one_row_per_id_with_latest_ts():
    df = pd.DataFrame({
        "id": [1, 2, 1, 2, 3],
        "ts": pd.to_datetime(["2024-01-03", "2024-01-01", "2024-01-02",
                              "2024-01-05", "2024-01-04"]),
        "val": [10.0, 20.0, 30.0, 40.0, 50.0],
    })
    out = new.f(df)
    assert sorted(out["id"]) == [1, 2, 3]
    assert out.set_index("id")["val"].to_dict() == {1: 10.0, 2: 40.0, 3: 50.0}


def test_null_ids_dropped_like_old():
    df = pd.DataFrame({
        "id": [1.0, np.nan, 1.0, np.nan],
        "ts": pd.to_datetime(["2024-01-01", "2024-01-02",
                              "2024-01-03", "2024-01-04"]),
        "val": [1.0, 2.0, 3.0, 4.0],
    })
    pdt.assert_frame_equal(new.f(df), old.f(df))


def test_does_not_mutate_input():
    df = _random_df(7)
    before = df.copy()
    new.f(df)
    pdt.assert_frame_equal(df, before)
