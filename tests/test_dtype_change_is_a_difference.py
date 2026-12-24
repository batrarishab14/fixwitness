"""Regression tests."""
from __future__ import annotations

import pytest

pytest.importorskip("pandas")

from fixwitness.equiv.adapter import Table  # noqa: E402
from fixwitness.equiv.types import compare_tables  # noqa: E402


def _t(dtype, stack="pandas", rows=((1,), (2,))):
    return Table(["n"], list(rows), dtypes=(stack, [dtype]))


def test_int_width_change_is_reported():
    d = compare_tables(_t("int64"), _t("int32"))
    assert len(d) == 1 and d[0].kind == "dtype" and d[0].column == "n"


def test_int_to_float_is_reported():
    assert compare_tables(_t("int64"), _t("float64"))[0].kind == "dtype"


def test_nullable_and_unit_and_string_spellings_are_not_a_change():
    assert compare_tables(_t("int64"), _t("Int64")) == []
    assert compare_tables(_t("datetime64[ns]"), _t("datetime64[us]")) == []
    assert compare_tables(_t("object"), _t("str")) == []


def test_other_stack_or_no_dtypes_or_no_rows_or_all_null_are_not_compared():
    assert compare_tables(_t("int64", "pandas"), _t("Int32", "polars")) == []
    assert compare_tables(Table(["n"], [(1,), (2,)]), _t("int32")) == []
    assert compare_tables(_t("int64", rows=()), _t("int32", rows=())) == []
    assert compare_tables(_t("float64", rows=((None,),)), _t("object", rows=((None,),))) == []


def test_value_difference_still_wins():
    assert compare_tables(_t("int64", rows=((1,),)), _t("int32", rows=((2,),)))[0].kind == "cell"


def test_end_to_end_verify(tmp_path):
    from fixwitness import cli
    old = tmp_path / "old.py"
    new = tmp_path / "new.py"
    old.write_text('import pandas as pd\n\n\ndef f(df: pd.DataFrame) -> pd.DataFrame:\n'
                   '    return df.groupby("k", as_index=False).agg(n=("v", "count"))\n')
    new.write_text('import pandas as pd\n\n\ndef f(df: pd.DataFrame) -> pd.DataFrame:\n'
                   '    out = df.groupby("k", as_index=False).agg(n=("v", "count"))\n'
                   '    out["n"] = out["n"].astype("int32")\n    return out\n')
    assert cli.main(["verify", str(old), str(new), "--schema", "k=str,v=int"]) != 0
    assert cli.main(["verify", str(old), str(old), "--schema", "k=str,v=int"]) == 0
