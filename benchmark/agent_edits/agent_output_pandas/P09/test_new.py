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

def test_matches_old_with_ties_and_nan():
    df = pd.DataFrame({"amount": [5.0, np.nan, 5.0, 5.0, 1.0]})
    pdt.assert_frame_equal(f(df), f_old(df))


def test_top_three_descending_and_nan_free():
    df = pd.DataFrame({"amount": [np.nan, 1.0, 4.0, 2.0, 3.0]})
    out = f(df)
    assert list(out["amount"]) == [4.0, 3.0, 2.0]
