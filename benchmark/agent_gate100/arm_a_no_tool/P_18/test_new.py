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
        'g': ['x', 'y', 'x', 'z', 'y'],
        'x': [1.0, 2.0, 3.0, 4.0, 5.0],
        'y': [10.0, 20.0, 5.0, 7.0, 30.0],
    })


def test_matches_old_output():
    pdt.assert_frame_equal(new.f(sample()), old.f(sample()))


def test_columns():
    assert list(new.f(sample()).columns) == ['g', 'x_sum', 'x_mean', 'y_max']


def test_values():
    res = new.f(sample()).set_index('g')
    assert res.loc['x'].tolist() == [4.0, 2.0, 10.0]
    assert res.loc['y'].tolist() == [7.0, 3.5, 30.0]
    assert res.loc['z'].tolist() == [4.0, 4.0, 7.0]


def test_random_matches_old():
    rng = np.random.default_rng(5)
    df = pd.DataFrame({'g': rng.choice(list('pqrs'), 200),
                       'x': rng.normal(size=200),
                       'y': rng.normal(size=200)})
    pdt.assert_frame_equal(new.f(df), old.f(df))
