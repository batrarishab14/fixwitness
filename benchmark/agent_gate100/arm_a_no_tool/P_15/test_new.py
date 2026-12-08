import importlib.util
import os

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))


def _load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


new = _load("new")
old = _load("old")


def sample():
    return pd.DataFrame({'cat': ['a', 'b', 'a', 'c', 'a', 'b', 'd']})


def _as_dict(res):
    return dict(zip(res['cat'], res['n']))


def test_counts_match_old():
    df = sample()
    assert _as_dict(new.f(df)) == _as_dict(old.f(df))


def test_columns():
    assert list(new.f(sample()).columns) == ['cat', 'n']


def test_sorted_by_count_descending():
    n = new.f(sample())['n'].tolist()
    assert n == sorted(n, reverse=True)
    assert new.f(sample()).iloc[0]['cat'] == 'a'


def test_nan_categories_dropped_like_old():
    df = pd.DataFrame({'cat': ['a', np.nan, 'a', 'b', np.nan]})
    assert _as_dict(new.f(df)) == _as_dict(old.f(df)) == {'a': 2, 'b': 1}


def test_empty_input():
    df = pd.DataFrame({'cat': pd.Series([], dtype='object')})
    res = new.f(df)
    assert list(res.columns) == ['cat', 'n']
    assert len(res) == 0


def test_random_matches_old():
    rng = np.random.default_rng(4)
    df = pd.DataFrame({'cat': rng.choice(list('abcdefg'), 400)})
    assert _as_dict(new.f(df)) == _as_dict(old.f(df))
