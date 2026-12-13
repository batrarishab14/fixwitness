"""pandas -> Polars check on four real migration functions (benchmark/pandas_polars_outside, M01/M09/M10/M12):
  M01, M10: real null-dependent differences -> still FAIL, and the counterexample says which column needs a null
  M09: the function expects a frame indexed by the key; inputs are built that way (no more Int64 crashes), the
       remaining difference is real and only with null keys (ILLEGAL_INPUT when the key is declared not_null)
  M12: the difference exists only for pandas' nullable Int64 -> UNSURE, not FAIL"""
import json
from pathlib import Path

import pytest

pytest.importorskip("pandas")
pytest.importorskip("polars")

from fixwitness.equiv.callargs import keyed_frame_params
from fixwitness.equiv.engine import summary_text, verify_change

CASES = Path(__file__).resolve().parent.parent / "benchmark" / "pandas_polars_outside" / "cases"


def _run(prefix, schema=None):
    d = next(CASES.glob(prefix + "_*"))
    fn = json.loads((d / "meta.json").read_text())["function"]
    return verify_change(f"{d}/after.py:{fn}", None, f"{d}/before.py:{fn}", schema, None, 3, False, None)


def test_m01_still_fails_and_names_the_null_column():
    r = _run("M01")
    assert r["verdict"] == "FAIL" and r["status"] == "FAIL_DIVERGENCE"
    assert r["counterexample"]["needs_null_in"]
    assert "needs a null in column" in summary_text(r)


def test_m10_still_fails_and_names_the_null_column():
    r = _run("M10")
    assert r["verdict"] == "FAIL" and r["status"] == "FAIL_DIVERGENCE"
    assert r["counterexample"]["needs_null_in"] == ["PLAYER_ID"]
    assert "needs a null in column PLAYER_ID" in summary_text(r)


def test_m09_inputs_are_keyed_and_difference_needs_null_keys():
    import fixwitness.equiv.pandas_adapter  # noqa: F401  (registers)
    d = next(CASES.glob("M09_*"))
    import importlib.util
    spec = importlib.util.spec_from_file_location("m09_before", d / "before.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert keyed_frame_params(mod._replace_rows) == ["indexed"]
    r = _run("M09")
    assert r["inputs_old_crashed"] <= 3          # was 29 of 45: the old code ran on a RangeIndex frame with Int64 NA
    legal = _run("M09", {"a": {"kind": "int", "not_null": True}, "b": "float", "c": "str"})
    assert legal["verdict"] == "ILLEGAL_INPUT"   # no difference when the key is never null


def test_m12_only_nullable_int64_is_unsure_not_fail():
    r = _run("M12")
    assert r["verdict"] == "INCONCLUSIVE" and r["status"] == "UNSURE"
    assert "Int64" in r["reason"] and "counterexample" in r
    assert "UNSURE" in summary_text(r) or "INCONCLUSIVE" in summary_text(r)
