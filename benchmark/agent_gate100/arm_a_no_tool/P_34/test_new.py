import importlib.util
from pathlib import Path

import numpy as np
import pandas as pd
import pandas.testing as pdt

HERE = Path(__file__).resolve().parent


def _load(name, filename):
    spec = importlib.util.spec_from_file_location(name, HERE / filename)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


new = _load("new_mod", "new.py")
old = _load("old_mod", "old.py")


def test_explicit_values():
    df = pd.DataFrame({"v": [-2.5, 0.0, 3.0], "w": [50.0, 100.0, 150.5]})
    out = new.f(df)
    assert out["v"].tolist() == [0.0, 0.0, 3.0]
    assert out["w"].tolist() == [50.0, 100.0, 100.0]


def test_matches_old_on_random_data():
    rng = np.random.default_rng(2)
    df = pd.DataFrame({"v": rng.normal(0, 5, 500), "w": rng.normal(80, 40, 500)})
    pdt.assert_frame_equal(new.f(df), old.f(df))


def test_nan_preserved_like_old():
    df = pd.DataFrame({"v": [None, -1.0, 2.0], "w": [200.0, None, 10.0]})
    pdt.assert_frame_equal(new.f(df), old.f(df))


def test_input_not_mutated_and_other_columns_kept():
    df = pd.DataFrame({"v": [-1.0], "w": [101.0], "keep": ["x"]})
    before = df.copy()
    out = new.f(df)
    pdt.assert_frame_equal(df, before)
    assert list(out.columns) == ["v", "w", "keep"]
    assert out["keep"].tolist() == ["x"]
