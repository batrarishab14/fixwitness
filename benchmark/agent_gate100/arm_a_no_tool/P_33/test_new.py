import importlib.util
from pathlib import Path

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

NAMES = [
    "  Alice  ",
    "BOB",
    "carol   smith",
    "dave\tx",
    "   ",
    "",
    "Éva  Ünïcode ",
    "x  y  z",
]


def test_explicit_values():
    df = pd.DataFrame({"name": ["  Alice  ", "BOB", "carol   smith"]})
    out = new.f(df)
    assert out["clean"].tolist() == ["alice", "bob", "carol  smith"]


def test_matches_old_output():
    df = pd.DataFrame({"name": NAMES})
    pdt.assert_frame_equal(new.f(df), old.f(df))


def test_input_not_mutated_and_columns_kept():
    df = pd.DataFrame({"name": ["  Alice  "], "other": [1]})
    before = df.copy()
    out = new.f(df)
    pdt.assert_frame_equal(df, before)
    assert list(out.columns) == ["name", "other", "clean"]
    assert out["other"].tolist() == [1]


def test_empty_input():
    df = pd.DataFrame({"name": pd.Series([], dtype=str)})
    out = new.f(df)
    assert len(out) == 0
    assert "clean" in out.columns
