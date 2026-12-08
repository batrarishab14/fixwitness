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
    return pd.DataFrame({'k': [1, 3, 4, 5, 2, 3], 'v': [1.0, 2.0, 3.0, 4.0, 5.0, 6.0]})


def test_matches_old_output():
    df = sample()
    pdt.assert_frame_equal(new.f(df), old.f(df))


def test_names_including_missing_keys():
    res = new.f(sample())
    assert res['name'].iloc[:3].tolist() == ['a', 'c', 'd']
    assert pd.isna(res['name'].iloc[3])
    assert res['name'].iloc[4:].tolist() == ['b', 'c']


def test_row_order_and_count_kept():
    df = sample()
    res = new.f(df)
    assert len(res) == len(df)
    assert res['k'].tolist() == df['k'].tolist()


def test_index_preserved():
    df = sample()
    df.index = list('pqrstu')
    res = new.f(df)
    assert list(res.index) == list('pqrstu')


def test_existing_name_column_overwritten_like_old():
    df = sample()
    df['name'] = 'zzz'
    pdt.assert_frame_equal(new.f(df), old.f(df))


def test_input_not_mutated():
    df = sample()
    before = df.copy()
    new.f(df)
    pdt.assert_frame_equal(df, before)


def test_random_matches_old():
    rng = np.random.default_rng(1)
    df = pd.DataFrame({'k': rng.integers(0, 8, 300), 'v': rng.normal(size=300)})
    pdt.assert_frame_equal(new.f(df), old.f(df))
