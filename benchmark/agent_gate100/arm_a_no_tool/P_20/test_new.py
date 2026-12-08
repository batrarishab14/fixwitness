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
        'g': ['a', 'a', 'a', 'b', 'b', 'c', 'a', 'b'],
        'v': [1.0, 5.0, 3.0, 2.0, 9.0, 4.0, 5.0, np.nan],
    })


def test_matches_old_values_and_index():
    # with pandas 3 the old groupby.apply drops the group column 'g'; the new
    # output keeps every column, so compare everything except 'g'
    got = new.f(sample())
    want = old.f(sample())
    assert list(got.columns) == ['g', 'v']
    pdt.assert_frame_equal(got[['v']], want[['v']])
    assert list(got.index) == list(want.index)


def test_top_two_per_group():
    res = new.f(sample())
    got = {g: sorted(v.tolist(), reverse=True) for g, v in res.groupby('g')['v']}
    assert got == {'a': [5.0, 5.0], 'b': [9.0, 2.0], 'c': [4.0]}


def test_nan_values_excluded():
    res = new.f(sample())
    assert not res['v'].isna().any()


def test_index_labels_kept():
    df = sample()
    df.index = list('abcdefgh')
    res = new.f(df)
    assert set(res.index) <= set(df.index)
    pdt.assert_frame_equal(res[['v']], old.f(df)[['v']])


def test_random_matches_old_values():
    rng = np.random.default_rng(6)
    df = pd.DataFrame({'g': rng.choice(list('pqrst'), 300),
                       'v': rng.integers(0, 50, 300).astype(float)})
    # the old output has no 'g' in pandas 3, so compare per-group top-2 values from the
    # input directly (old values are re-attached by group via the input labels)
    top_new = new.f(df)
    want = {g: sorted(v.nlargest(2).tolist()) for g, v in df.groupby('g')['v']}
    got = {g: sorted(v.tolist()) for g, v in top_new.groupby('g')['v']}
    assert got == want
    assert list(top_new.columns) == ['g', 'v']
    pdt.assert_frame_equal(top_new[['v']], old.f(df)[['v']])


def test_input_not_mutated():
    df = sample()
    before = df.copy()
    new.f(df)
    pdt.assert_frame_equal(df, before)
