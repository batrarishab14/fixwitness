"""The file under comparison must be the file that runs: an already imported package of the same name hides it."""
import importlib
import subprocess
import sys

import pytest

from fixwitness.equiv import repoload


def _package(root, name, body):
    pkg = root / name
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text("")
    (pkg / "helpers.py").write_text("K = 1\n")
    (pkg / "job.py").write_text("from .helpers import K\n\ndef run(x):\n    return " + body + "\n")
    return pkg / "job.py"


def test_installed_copy_that_is_already_imported_is_not_run_in_place_of_the_repo_file(tmp_path, monkeypatch):
    name = "fw_shadowed_pkg"
    _package(tmp_path / "site", name, "x + K")
    target = _package(tmp_path / "repo", name, "x - K")
    subprocess.run(["git", "init", "-q", str(tmp_path / "repo")], check=True)
    monkeypatch.setattr(sys, "path", [str(tmp_path / "site"), *sys.path])
    importlib.import_module(name)          # as pandas or narwhals are by the time a user's file is loaded
    try:
        with pytest.raises(ImportError, match="hides this repository's copy"):
            repoload.load_module(target, "after")
    finally:
        for m in [m for m in sys.modules if m.split(".")[0] == name]:
            del sys.modules[m]
