import importlib.util
import os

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
    return pd.DataFrame({'a': [1, 2, 3, 4, 5, 6], 'b': [1.0, 2.0, 3.0, 4.0, 5.0, 6.0]})


def test_matches_old_values():
    # old builds object-dtype columns through concat; compare values only
    pdt.assert_frame_equal(new.f(sample()), old.f(sample()), check_dtype=False)


def test_keeps_even_rows():
    res = new.f(sample())
    assert res['a'].tolist() == [2, 4, 6]
    assert res['b'].tolist() == [2.0, 4.0, 6.0]


def test_index_reset():
    df = sample()
    df.index = list(range(10, 16))
    assert list(new.f(df).index) == [0, 1, 2]


def test_columns_and_dtypes():
    df = sample()
    res = new.f(df)
    assert list(res.columns) == ['a', 'b']
    assert res['a'].dtype == df['a'].dtype


def test_no_matches():
    df = pd.DataFrame({'a': [1, 3, 5], 'b': [1.0, 2.0, 3.0]})
    res = new.f(df)
    assert len(res) == 0
    assert list(res.columns) == ['a', 'b']


def test_input_not_mutated():
    df = sample()
    before = df.copy()
    new.f(df)
    pdt.assert_frame_equal(df, before)
