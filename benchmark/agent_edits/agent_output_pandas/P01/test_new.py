import importlib.util
import os

import numpy as np
import pandas as pd
import pandas.testing as pdt


def _load(name):
    path = os.path.join(os.path.dirname(__file__), name)
    spec = importlib.util.spec_from_file_location(name[:-3], path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


f = _load("new.py").f
f_old = _load("old.py").f


def _sample():
    return pd.DataFrame(
        {
            "id": [1, 2, 3, 4, 5],
            "cust": ["a", "b", None, "a", "x"],
            "amount": [50.0, np.nan, 150.0, 0.0, 20.0],
        }
    )

def test_matches_old_on_nan_inputs():
    df = _sample()
    pdt.assert_series_equal(f(df), f_old(df))


def test_explicit_group_sums():
    df = _sample()
    expected = pd.Series(
        [50.0, 0.0, 20.0],
        index=pd.Index(["a", "b", "x"], name="cust"),
        name="amount",
    )
    pdt.assert_series_equal(f(df), expected)
