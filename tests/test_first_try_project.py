"""`fixwitness try`: get past commits dbt cannot compile, and import a project that is not installed."""
import subprocess
import zipfile
from pathlib import Path

import pytest

from fixwitness import tryit


def _git(root, *args):
    return subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
                          check=True, capture_output=True, text=True).stdout


def _write(root, files):
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)


def _repo(root, commits):
    _git(root, "init", "-q")
    for i, commit in enumerate(commits):
        _write(root, commit)
        _git(root, "add", "-A")
        _git(root, "commit", "-qm", f"c{i}")
    return root


def _dbt_repo(root, edits):
    return _repo(root, [{"dbt_project.yml": "name: p\n", "models/a.sql": "select 0\n"},
                        *({"models/a.sql": f"select {i}\n"} for i in range(1, edits + 1))])


def _cannot_compile(where):
    return {"status": "UNVERIFIED", "reason": f"fixwitness dbt-check: dbt compile in {where} failed (dbt compile): "
                                              "Compilation Error in model a"}


def test_a_long_run_of_commits_dbt_cannot_compile_is_passed_over(tmp_path, monkeypatch, capsys):
    root = _dbt_repo(tmp_path, 30)
    tried = []

    def check(root, cand, *args, **kwargs):
        number = int(cand["subject"].split()[1].lstrip("c"))
        tried.append(number)
        if number > 15:   # dbt cannot build the old version of any of the newer changes
            return _cannot_compile("/tmp/fixwitness_base_x/base")
        return {"status": "DIFFERS", "reason": "a: rows differ", "detail": {}}

    monkeypatch.setattr(tryit, "check_one", check)
    assert tryit.run(str(root), budget=100) == 1
    assert tried[:3] == [30, 28, 26] and len(tried) <= 10 and tried[-1] <= 15   # every other one: its new side is known bad
    assert "dbt cannot compile the old version of this change: Compilation Error" in capsys.readouterr().out


def test_the_parent_of_a_change_whose_old_side_failed_is_not_tried(tmp_path, monkeypatch):
    root = _dbt_repo(tmp_path, 3)
    tried = []

    def check(root, cand, *args, **kwargs):
        tried.append(cand["subject"].split()[1])
        return _cannot_compile("/tmp/fixwitness_base_x/base") if len(tried) == 1 else \
            {"status": "SAME", "reason": "a", "detail": {}}

    monkeypatch.setattr(tryit, "check_one", check)
    assert tryit.run(str(root), budget=100) == 0
    assert tried == ["c3", "c1"]   # c2's new side is the content that did not compile


def test_no_answer_names_where_it_stopped(capsys):
    cand = {"path": "models/x.py"}
    tryit._no_answer([(cand, {"status": "UNVERIFIED", "reason": tryit.TOO_LONG}),
                      (cand, {"status": "UNVERIFIED", "reason": "x: not checked: the time limit for the whole run "
                                                                "was reached"})], print)
    assert "2x it ran out of time (first in models/x.py)" in capsys.readouterr().out


def test_import_root_finds_the_projects_own_package(tmp_path):
    _write(tmp_path, {"python/pyproject.toml": "", "python/tempo/__init__.py": "", "python/tempo/tsdf.py": "",
                      "python/tempo/numpy.py": "", "other/src/lib/__init__.py": "", "other/setup.py": "",
                      "other/src/lib/core.py": ""})
    assert tryit.import_root(tmp_path, "python/tempo/tsdf.py", "tempo") == "python"
    assert tryit.import_root(tmp_path, "python/tempo/tsdf.py", "numpy") is None   # a module inside the package
    assert tryit.import_root(tmp_path, "other/src/lib/core.py", "lib") == "other/src"
    assert tryit.project_folder(tmp_path, "python/tempo/tsdf.py") == "python"


def test_built_files_are_added_and_committed_files_are_never_replaced(tmp_path):
    dest = tmp_path / "tree"
    _write(dest, {"pkg/__init__.py": "committed\n"})
    wheel = tmp_path / "pkg-1-py3-none-any.whl"
    with zipfile.ZipFile(wheel, "w") as z:
        for name, text in {"pkg/__init__.py": "built\n", "pkg/_version.py": "v = '1'\n", "pkg/_lib.so": "bin",
                           "pkg-1.dist-info/METADATA": "Name: pkg\n", "../escape.py": "x", "stray/mod.py": "x",
                           "pkg-1.data/scripts/tool": "x"}.items():
            z.writestr(name, text)
    assert tryit.lay_out(wheel, dest) == 3
    assert (dest / "pkg/__init__.py").read_text() == "committed\n"
    assert (dest / "pkg/_version.py").is_file() and (dest / "pkg/_lib.so").is_file()
    assert (dest / "pkg-1.dist-info/METADATA").is_file()
    assert not (tmp_path / "escape.py").exists() and not (dest / "stray").exists()


def test_helpers_changed_in_the_same_commit_are_not_shared_between_the_sides(tmp_path, monkeypatch):
    base = {"python/pyproject.toml": "", "python/tempo/__init__.py": "", "python/tempo/a.py": "x = 1\n",
            "python/tempo/b.py": "y = 1\n"}
    root = _repo(tmp_path, [base, {"python/tempo/a.py": "x = 2\n", "python/tempo/b.py": "y = 2\n"},
                            {"python/tempo/a.py": "x = 3\n"}])
    monkeypatch.setattr(tryit, "build_wheel", lambda *a: None)
    both, alone = _git(root, "log", "--format=%H").split()[1], _git(root, "rev-parse", "HEAD").strip()
    env = {}
    cand = {"commit": both, "path": "python/tempo/a.py"}
    assert not tryit.install_project(root, root, cand, "tempo", env, 0, print) and "PYTHONPATH" not in env
    assert tryit.install_project(root, root, {**cand, "commit": alone}, "tempo", env, 0, print)
    assert env["PYTHONPATH"] == str(root / "python")


def test_a_package_in_a_subfolder_is_imported_and_checked(tmp_path, monkeypatch):
    helper = "def scale():\n    return 2\n"
    code = "from tempo.helper import scale\n\n\ndef double(x: int) -> int:\n    return x * scale()\n"
    root = _repo(tmp_path, [{"python/pyproject.toml": "", "python/tempo/__init__.py": "",
                             "python/tempo/helper.py": helper, "python/tempo/core.py": code},
                            {"python/tempo/core.py": code.replace("x * scale()", "x + scale()")}])
    monkeypatch.setattr(tryit, "build_wheel", lambda *a: None)
    source = str(Path(tryit.__file__).resolve().parents[1])
    monkeypatch.setenv("PYTHONPATH", source)
    cand = next(tryit.candidates(root), None) or {"commit": _git(root, "rev-parse", "HEAD").strip(),
                                                  "subject": "c1", "kind": "python", "path": "python/tempo/core.py"}
    res = tryit.check_one(root, cand, tryit.time.monotonic() + 150, print, tmp_path / "scratch")
    assert res["status"] == "DIFFERS", res["reason"]


def test_a_project_is_built_once_and_kept(tmp_path, monkeypatch):
    pytest.importorskip("setuptools")
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    (tmp_path / "repo").mkdir()
    root = _repo(tmp_path / "repo", [
        {"setup.py": "from pathlib import Path\nfrom setuptools import setup\n"
                     "Path('pkg/_version.py').write_text('v = 1\\n')\nsetup(name='pkg', version='1', packages=['pkg'])\n",
         "pkg/__init__.py": ""}])
    head = _git(root, "rev-parse", "HEAD").strip()
    wheel = tryit.build_wheel(root, ".", head, tryit.time.monotonic() + 120, lambda line: None)
    if wheel is None:
        pytest.skip("the project could not be built here (no pip, or no network for the build requirements)")
    assert tryit.build_wheel(root, ".", head, 0, lambda line: None) == wheel
