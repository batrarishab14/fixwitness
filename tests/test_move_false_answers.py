"""Moves between libraries and harmless edits that were answered wrongly."""
import ast
import math

import pytest

from fixwitness.equiv import hardsame, moves
from fixwitness.equiv.values import describe


def _verify(tmp_path, old, new, schema=None):
    pytest.importorskip("pandas")
    pytest.importorskip("polars")
    from fixwitness.equiv.engine import verify_change
    (tmp_path / "old.py").write_text("import pandas as pd\n" + old)
    (tmp_path / "new.py").write_text("import polars as pl\n" + new)
    return verify_change(f"{tmp_path / 'new.py'}:f", None, f"{tmp_path / 'old.py'}:f", schema, None, 3, False, None)


def test_a_date_column_carried_across_libraries_is_the_same(tmp_path):
    got = _verify(tmp_path, "def f(df):\n    return df.reset_index(drop=True)\n", "def f(df):\n    return df\n", "d=date,k=str")
    assert got["status"] == "PASS", got


def test_a_shifted_timestamp_still_differs(tmp_path):
    got = _verify(tmp_path, "def f(df):\n    return df\n",
                  'def f(df):\n    return df.with_columns(pl.col("d").cast(pl.Datetime).dt.offset_by("1h"))\n', "d=date,k=str")
    assert got["status"] == "FAIL_DIVERGENCE", got


def test_a_module_is_named_not_walked():
    assert describe(math) == "module math"


def test_a_column_name_parameter_is_not_given_a_data_value():
    def f(df, key: str):
        return df.set_index(key)

    def g(df, label: str):
        return df[df["a"] == label]

    assert moves.read_shapes(f) == {}
    assert moves.read_shapes(g) == {"label": "str"}


def _labels(old, new):
    return [m[0] for m in hardsame._mutations(ast.parse(new).body[0], ast.parse(old).body[0], True)]


def test_a_spelled_out_default_is_not_broken():
    old = "def f(df):\n    return df.sort(['a'])\n"
    assert not any("left out" in x for x in _labels(old, "def f(df):\n    return df.sort(['a'], descending=[False])\n"))
    assert any("left out" in x for x in _labels(old, "def f(df):\n    return df.sort(['a'], descending=[True])\n"))


def test_resetting_group_keys_is_not_broken():
    new = "def f(df):\n    return df.groupby('k').sum()\n"
    old = "def f(df):\n    return df.groupby('k').agg(t=('v', 'sum')).reset_index()\n"
    assert not any("reset_index()` skipped" in x for x in _labels(new, old))
