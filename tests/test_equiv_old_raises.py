"""An edit that stops the old code raising: every old run fails on a changed line and the new code returns."""

import pytest

pytest.importorskip("pandas")

from fixwitness.equiv.engine import verify_change  # noqa: E402

OLD = """import pandas as pd


def total(df):
    # SCHEMA columns: a int
    scale = df["a"].no_such_attribute
    return df.assign(b=df["a"] * scale)
"""


def _check(tmp_path, old, new):
    (tmp_path / "old.py").write_text(old)
    (tmp_path / "new.py").write_text(new)
    return verify_change(f"{tmp_path / 'new.py'}:total", before_path=str(tmp_path / "old.py"), schema="a=int")


def test_old_raising_on_a_changed_line_is_reported(tmp_path):
    res = _check(tmp_path, OLD, OLD.replace('scale = df["a"].no_such_attribute', "scale = 2"))
    assert res["verdict"] == "FAIL", res
    assert "the old code raises" in res["counterexample"]["difference"]["detail"]


def test_old_raising_elsewhere_gives_no_verdict(tmp_path):
    old = OLD.replace("    scale =", '    df["missing"]\n    scale =').replace("no_such_attribute", "max()")
    res = _check(tmp_path, old, old.replace("b=df", "c=df"))
    assert res["verdict"] == "INCONCLUSIVE", res
