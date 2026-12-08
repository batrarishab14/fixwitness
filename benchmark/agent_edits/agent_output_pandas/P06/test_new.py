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

def test_matches_old_with_nan_first_row():
    df = pd.DataFrame(
        {"id": [1, 2, 3, 4], "cust": ["a", "b", None, "a"], "amount": [np.nan, 2.0, 3.0, 5.0]}
    )
    pdt.assert_frame_equal(f(df), f_old(df))


def test_one_row_per_customer():
    df = pd.DataFrame({"id": [1, 2, 3], "cust": ["a", "a", "b"], "amount": [1.0, 2.0, 3.0]})
    out = f(df)
    assert list(out["cust"]) == ["a", "b"]
    assert list(out["id"]) == [1, 3]
