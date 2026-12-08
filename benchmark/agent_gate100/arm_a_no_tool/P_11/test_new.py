import importlib.util
import os

import numpy as np
import pandas as pd
import pandas.testing as pdt

HERE = os.path.dirname(os.path.abspath(__file__))


def _load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


new = _load("new")
old = _load("old")


def sample():
    return pd.DataFrame({
        "ts": pd.Series([
            pd.Timestamp("2024-01-05"),
            pd.Timestamp("2024-01-20"),
            pd.Timestamp("2024-02-01"),
            pd.Timestamp("2023-12-31 23:59"),
            pd.Timestamp("2024-02-29"),
        ]),
        "v": [1.0, 2.5, -0.5, 4.0, 10.0],
    })


def test_matches_old_output():
    df = sample()
    pdt.assert_frame_equal(new.f(df), old.f(df))


def test_monthly_sums():
    res = new.f(sample()).set_index("month")["v"]
    assert res.to_dict() == {"2023-12": 4.0, "2024-01": 3.5, "2024-02": 9.5}


def test_columns():
    assert list(new.f(sample()).columns) == ["month", "v"]


def test_input_not_mutated():
    df = sample()
    before = df.copy()
    new.f(df)
    pdt.assert_frame_equal(df, before)


def test_empty_input():
    df = pd.DataFrame({"ts": pd.Series([], dtype="datetime64[ns]"), "v": pd.Series([], dtype="float64")})
    res = new.f(df)
    assert list(res.columns) == ["month", "v"]
    assert len(res) == 0


def test_random_matches_old():
    rng = np.random.default_rng(0)
    ts = pd.Timestamp("2020-01-01") + pd.to_timedelta(rng.integers(0, 4 * 365 * 24, 500), unit="h")
    df = pd.DataFrame({"ts": ts, "v": rng.normal(size=500)})
    pdt.assert_frame_equal(new.f(df), old.f(df))
