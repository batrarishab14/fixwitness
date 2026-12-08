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
    return pd.DataFrame({'code': ['a', 'b', 'c', 'a', np.nan, 'Alpha', 'b']})


def test_matches_old_output():
    df = sample()
    pdt.assert_frame_equal(new.f(df), old.f(df))


def test_mapping_and_passthrough():
    res = new.f(sample())
    assert res['name'].tolist()[:4] == ['Alpha', 'Beta', 'c', 'Alpha']
    assert res['name'].iloc[5] == 'Alpha'
    assert res['name'].iloc[6] == 'Beta'
    assert pd.isna(res['name'].iloc[4])


def test_code_column_untouched():
    df = sample()
    res = new.f(df)
    pdt.assert_series_equal(res['code'], df['code'])


def test_input_not_mutated():
    df = sample()
    before = df.copy()
    new.f(df)
    pdt.assert_frame_equal(df, before)
