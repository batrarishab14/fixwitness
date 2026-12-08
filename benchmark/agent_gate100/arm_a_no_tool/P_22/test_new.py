import importlib.util
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent


def _load(name):
    spec = importlib.util.spec_from_file_location(name, HERE / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


new = _load("new")
old = _load("old")


def _frame():
    ts = pd.to_datetime([
        "2024-01-01 08:00",
        "2024-01-01 20:00",
        "2024-01-03 01:30",
        "2024-01-02 12:00",
        "2024-01-05 23:59",
    ])
    return pd.DataFrame({"ts": ts, "v": [1.0, 2.0, 4.0, 8.0, 16.0]})


def test_matches_old():
    df = _frame()
    pd.testing.assert_frame_equal(new.f(df), old.f(df))


def test_daily_sums():
    out = new.f(_frame())
    assert list(out.columns) == ["ts", "v"]
    got = dict(zip(out["ts"], out["v"]))
    assert got[pd.Timestamp("2024-01-01")] == 3.0
    assert got[pd.Timestamp("2024-01-02")] == 8.0
    assert got[pd.Timestamp("2024-01-03")] == 4.0
    assert got[pd.Timestamp("2024-01-05")] == 16.0


def test_empty_day_is_zero_and_present():
    out = new.f(_frame())
    row = out[out["ts"] == pd.Timestamp("2024-01-04")]
    assert len(row) == 1
    assert row["v"].iloc[0] == 0.0


def test_sorted_by_day_and_index_reset():
    out = new.f(_frame())
    assert out["ts"].is_monotonic_increasing
    assert list(out.index) == list(range(len(out)))


def test_input_not_mutated():
    df = _frame()
    before = df.copy()
    new.f(df)
    pd.testing.assert_frame_equal(df, before)
