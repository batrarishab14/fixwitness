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
    return pd.DataFrame({'acct': ['x', 'y', 'x', 'y', 'x'], 'amt': [1.0, 2.0, 3.0, -1.0, 4.0]})


def test_matches_old_output():
    df = sample()
    pdt.assert_frame_equal(new.f(df), old.f(df))


def test_running_values():
    assert new.f(sample())['running'].tolist() == [1.0, 2.0, 4.0, 1.0, 8.0]


def test_order_and_index_preserved():
    df = sample()
    df.index = [10, 11, 12, 13, 14]
    res = new.f(df)
    assert list(res.index) == [10, 11, 12, 13, 14]
    assert res['acct'].tolist() == df['acct'].tolist()


def test_nan_propagates_like_old():
    df = pd.DataFrame({'acct': ['x', 'x', 'x', 'y', 'y'], 'amt': [1.0, np.nan, 2.0, 5.0, 6.0]})
    pdt.assert_frame_equal(new.f(df), old.f(df))


def test_random_with_nans_matches_old():
    rng = np.random.default_rng(2)
    amt = rng.normal(size=300)
    amt[rng.random(300) < 0.1] = np.nan
    df = pd.DataFrame({'acct': rng.choice(list('abc'), 300), 'amt': amt})
    pdt.assert_frame_equal(new.f(df), old.f(df))


def test_input_not_mutated():
    df = sample()
    before = df.copy()
    new.f(df)
    pdt.assert_frame_equal(df, before)
