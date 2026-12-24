"""Regression tests."""
from __future__ import annotations

import pytest

pytest.importorskip("pandas")

from fixwitness import cli  # noqa: E402
from fixwitness.equiv import linecov  # noqa: E402

OLD = '''import pandas as pd


def f(df: pd.DataFrame) -> pd.DataFrame:
    if len(df.columns) > 50:
        return df.assign(z=1)
    return df.groupby("k", as_index=False).agg(n=("v", "count"))
'''


def _verify(tmp_path, new_src, capsys):
    old, new = tmp_path / "old.py", tmp_path / "new.py"
    old.write_text(OLD)
    new.write_text(new_src)
    code = cli.main(["verify", str(old), str(new), "--schema", "k=str,v=int"])
    return code, capsys.readouterr().out


def test_edit_behind_an_unreachable_branch_is_not_a_pass(tmp_path, capsys):
    code, out = _verify(tmp_path, OLD.replace("z=1", "z=2"), capsys)
    assert code != 0 and "[PASS]" not in out and "changed lines" in out


def test_edit_on_the_main_path_is_still_found(tmp_path, capsys):
    code, out = _verify(tmp_path, OLD.replace('("v", "count"))', '("v", "count"), m=("v", "sum"))'), capsys)
    assert "FAIL_DIVERGENCE" in out


def test_refactor_on_the_main_path_still_passes(tmp_path, capsys):
    new = OLD.replace('    return df.groupby("k", as_index=False).agg(n=("v", "count"))',
                      '    g = df.groupby("k", as_index=False)\n    return g.agg(n=("v", "count"))')
    code, out = _verify(tmp_path, new, capsys)
    assert code == 0 and "[PASS]" in out


def test_changed_lines_ignore_docstrings_and_comments():
    import linecache
    old_src = 'def f(x):\n    """old doc"""\n    return x + 1\n'
    new_src = 'def f(x):\n    """new doc"""\n    # comment\n    return x + 2\n'
    linecache.cache["fake_old.py"] = (len(old_src), None, old_src.splitlines(True), "fake_old.py")
    linecache.cache["fake_new.py"] = (len(new_src), None, new_src.splitlines(True), "fake_new.py")
    ns_o: dict = {}
    ns_n: dict = {}
    exec(compile(old_src, "fake_old.py", "exec"), ns_o)
    exec(compile(new_src, "fake_new.py", "exec"), ns_n)
    old, new = linecov.changed_lines(ns_o["f"], ns_n["f"])
    assert sum(len(v) for v in old.values()) == 1 and sum(len(v) for v in new.values()) == 1
