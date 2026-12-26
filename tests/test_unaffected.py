import subprocess

import pytest

from fixwitness.checkedit import check_edit, render
from fixwitness.equiv import unaffected


def _repo(tmp_path, old: str, new: str, extra: dict | None = None):
    git = ["git", "-C", str(tmp_path), "-c", "user.name=t", "-c", "user.email=t@example.com"]
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / "m.py").write_text(old)
    subprocess.run([*git, "add", "-A"], check=True)
    subprocess.run([*git, "commit", "-qm", "base"], check=True)
    (tmp_path / "m.py").write_text(new)
    for name, text in (extra or {}).items():
        (tmp_path / name).write_text(text)
    return f"{tmp_path / 'm.py'}:f"


BASE = "def helper(x):\n    return x + 1\n\n\ndef other(x):\n    return x\n\n\ndef f(x):\n    return helper(x)\n"


def test_change_outside_what_it_calls_is_unaffected(tmp_path):
    target = _repo(tmp_path, BASE, BASE.replace("return x\n\n", "return -x\n\n"))
    assert "not reachable" in unaffected.check(target)


def test_docstring_edit_is_unaffected(tmp_path):
    target = _repo(tmp_path, BASE, BASE.replace("def f(x):\n", 'def f(x):\n    """Adds one."""\n'))
    assert "comments, docstrings" in unaffected.check(target)


@pytest.mark.parametrize("old,new", [
    (BASE, BASE.replace("x + 1", "x + 2")),                                  # a helper it calls
    (BASE, BASE.replace("return helper(x)", "return helper(x) + 0")),         # itself
    (BASE, BASE + "\n\nhelper = other\n"),                                    # module code rebinding a helper
    (BASE, BASE + "\n\nimport atexit\n"),                                     # an import may run code
    ("class A:\n    def __add__(self, o):\n        return 1\n\n\ndef f(x):\n    return x + 1\n",
     "class A:\n    def __add__(self, o):\n        return 2\n\n\ndef f(x):\n    return x + 1\n"),
    ("def f(x):\n    return getattr(x, 'a_' + x.kind)()\n\n\ndef a_b():\n    return 1\n",
     "def f(x):\n    return getattr(x, 'a_' + x.kind)()\n\n\ndef a_b():\n    return 2\n"),
    ("from typing import overload\n\n\n@overload\ndef f(x: int) -> int: ...\n\n\ndef f(x):\n    return x\n",
     "from typing import overload\n\n\n@overload\ndef f(x: int) -> int: ...\n\n\ndef f(x):\n    return -x\n"),
    ("R = {}\n\n\ndef reg(g):\n    R['g'] = g\n    return g\n\n\n@reg\ndef g():\n    return 1\n\n\ndef f(x):\n    return R[x]()\n",
     "R = {}\n\n\ndef reg(g):\n    R['g'] = g\n    return g\n\n\n@reg\ndef g():\n    return 2\n\n\ndef f(x):\n    return R[x]()\n"),
])
def test_anything_that_could_reach_it_is_not(tmp_path, old, new):
    assert unaffected.check(_repo(tmp_path, old, new)) is None


def test_a_new_data_file_is_not(tmp_path):
    target = _repo(tmp_path, BASE, BASE, {"table.csv": "a\n"})
    assert unaffected.check(target) is None


def test_check_edit_reports_it_as_same(tmp_path):
    target = _repo(tmp_path, BASE.replace("return helper(x)", "return helper(x.frame)"),
                   BASE.replace("return helper(x)", "return helper(x.frame)").replace("return x\n\n", "return -x\n\n"))
    res = check_edit(target, out_dir=None)
    assert res["status"] == "SAME" and res["static"] and "not reachable" in render(res)


TWO = ("import pandas as pd\n\n\ndef double(df: pd.DataFrame):\n    return df.assign(y=df['x'] * 2)\n\n\n"
       "def triple(df: pd.DataFrame):\n    return df.assign(y=df['x'] * 3)\n\n\nLIMIT = 1\n")


def test_no_function_named_checks_each_changed_one(tmp_path):
    pytest.importorskip("pandas")
    target = _repo(tmp_path, TWO, TWO.replace("* 3", "* 4")).removesuffix(":f")
    res = check_edit(target, out_dir=None)
    assert res["status"] == "DIFFERS" and res["reason"].startswith("triple:") and res["functions"] == {"triple": "DIFFERS"}


def test_no_function_named_is_not_same_when_other_code_changed(tmp_path):
    pytest.importorskip("pandas")
    new = TWO.replace("df['x'] * 2", "2 * df['x']").replace("LIMIT = 1", "LIMIT = 2")
    res = check_edit(_repo(tmp_path, TWO, new).removesuffix(":f"), out_dir=None)
    assert res["status"] == "UNVERIFIED", res
