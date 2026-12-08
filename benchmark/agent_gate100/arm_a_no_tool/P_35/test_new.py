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
    df = pd.DataFrame({
        "g": ["a", "a", "a", "b"],
        "u": ["ann", "ann", "bob", "cy"],
        "x": [1.0, 2.0, 3.0, 4.0],
    })
    out = new.f(df).set_index("g")
    assert out.loc["a", "users"] == 2
    assert out.loc["a", "total"] == 6.0
    assert out.loc["b", "users"] == 1
    assert out.loc["b", "total"] == 4.0
    assert list(new.f(df).columns) == ["g", "users", "total"]


def test_matches_old_on_random_data():
    rng = np.random.default_rng(3)
    df = pd.DataFrame({
        "g": rng.choice(["a", "b", "c"], size=300),
        "u": rng.choice([f"user{i}" for i in range(20)], size=300),
        "x": rng.normal(size=300),
    })
    pdt.assert_frame_equal(new.f(df), old.f(df), check_dtype=False)
