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

def test_matches_old_with_nan_key():
    df = _sample()
    pdt.assert_frame_equal(f(df), f_old(df))


def test_customer_means_and_index_preserved():
    df = pd.DataFrame(
        {"cust": ["a", "a", "b"], "amount": [1.0, 3.0, 10.0]}, index=[7, 8, 9]
    )
    out = f(df)
    assert list(out.index) == [7, 8, 9]
    assert list(out["cust_avg"]) == [2.0, 2.0, 10.0]
