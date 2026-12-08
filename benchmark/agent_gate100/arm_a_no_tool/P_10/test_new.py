import importlib.util
import pathlib

import pandas as pd
import pandas.testing as pdt

HERE = pathlib.Path(__file__).resolve().parent


def _load(name):
    spec = importlib.util.spec_from_file_location(name, HERE / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


new = _load("new")
old = _load("old")


CODES = ["ab-cd", "xyz", "", "a-b-c", "ünï-ß", "-lead", "trail-", "same-same"]


def test_matches_old():
    df = pd.DataFrame({"code": CODES})
    pdt.assert_frame_equal(new.f(df), old.f(df))


def test_prefix_and_length_values():
    df = pd.DataFrame({"code": ["a-b-c", "xyz", ""]})
    out = new.f(df)
    assert out["prefix"].tolist() == ["a", "xyz", ""]
    assert out["n"].tolist() == [5, 3, 0]


def test_does_not_mutate_input():
    df = pd.DataFrame({"code": CODES})
    before = df.copy()
    new.f(df)
    pdt.assert_frame_equal(df, before)


def test_empty_frame():
    df = pd.DataFrame({"code": pd.Series([], dtype=object)})
    out = new.f(df)
    assert list(out.columns) == ["code", "prefix", "n"]
    assert len(out) == 0
