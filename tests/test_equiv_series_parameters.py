"""Functions that take one column (a Series) rather than a table, and modules that import both pandas and Polars."""
import importlib.util
import subprocess
import textwrap

import pytest

from fixwitness.equiv import callargs
from fixwitness.equiv.engine import verify_change

pytest.importorskip("pandas")

OLD = """
import pandas as pd

def doubled(col):
    return col.astype(col.dtype) * 2
"""


def _write(tmp_path, name, code):
    path = tmp_path / name
    path.write_text(textwrap.dedent(code))
    return path


def _load(path):
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_series_parameters_are_recognised_and_tables_are_not(tmp_path):
    module = _load(_write(tmp_path, "m.py", """
        def one(col):
            return col.dtype

        def two(a: "pd.Series", b: "pd.Series"):
            return a + b

        def table(df):
            return df.dtypes

        def by_name(x):
            return x["amount"].dtype
        """))
    assert callargs.series_params(module.one) == ["col"]
    assert callargs.series_params(module.two) == ["a", "b"]
    assert callargs.series_params(module.table) == []
    assert callargs.series_params(module.by_name) == []


def test_a_changed_column_function_is_compared(tmp_path):
    before = _write(tmp_path, "before.py", OLD)
    after = _write(tmp_path, "after.py", OLD.replace("* 2", "* 3"))
    result = verify_change(f"{after}:doubled", before_path=f"{before}:doubled")
    assert result["verdict"] == "FAIL", result.get("reason")
