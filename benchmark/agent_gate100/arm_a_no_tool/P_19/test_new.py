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
        'city': ['Paris', 'London', 'Rome', np.nan, 'Oslo', 'Paris', 'Berlin', 'paris'],
        'n': [1, 2, 3, 4, 5, 6, 7, 8],
    })


def test_matches_old_output():
    pdt.assert_frame_equal(new.f(sample()), old.f(sample()))


def test_keeps_only_listed_cities():
    res = new.f(sample())
    assert res['city'].tolist() == ['Paris', 'Rome', 'Oslo', 'Paris']
    assert res['n'].tolist() == [1, 3, 5, 6]


def test_original_index_kept():
    res = new.f(sample())
    assert list(res.index) == [0, 2, 4, 5]


def test_no_matches_gives_empty_frame():
    df = pd.DataFrame({'city': ['London', 'Berlin'], 'n': [1, 2]})
    res = new.f(df)
    assert len(res) == 0
    assert list(res.columns) == ['city', 'n']


def test_input_not_mutated():
    df = sample()
    before = df.copy()
    new.f(df)
    pdt.assert_frame_equal(df, before)
