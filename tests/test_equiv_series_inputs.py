"""A function of returns or prices takes a dated series, or a table of them, though it names no column."""
import subprocess

import pytest

pytest.importorskip("pandas")

from fixwitness.checkedit import check_edit   # noqa: E402

OLD = '''import pandas as pd


def tail(returns, cutoff=0.95):
    return abs(returns.quantile(cutoff) / returns.quantile(1 - cutoff))
'''


def _check(tmp_path, new):
    (tmp_path / "s.py").write_text(OLD)
    for a in (["init", "-q"], ["add", "-A"], ["-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "old"]):
        subprocess.run(["git", "-C", str(tmp_path), *a], check=True, capture_output=True)
    (tmp_path / "s.py").write_text(new)
    return check_edit(str(tmp_path / "s.py") + ":tail", out_dir=None)


def test_a_change_to_the_result_is_found_without_a_schema(tmp_path):
    res = _check(tmp_path, OLD.replace("returns.quantile(1 - cutoff)", "returns.quantile(cutoff)"))
    assert res["status"] == "DIFFERS", res


def test_a_change_that_only_shows_on_a_date_index_is_found(tmp_path):
    res = _check(tmp_path, OLD.replace("    return abs(", "    returns = returns[returns.index.month == 1]\n    return abs("))
    assert res["status"] == "DIFFERS", res
