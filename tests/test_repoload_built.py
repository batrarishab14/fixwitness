"""The old copy of the tree gets the working tree's built modules, unless the edit changes what they are built from."""
import subprocess

from fixwitness.equiv.repoload import base_tree


def _repo(tmp_path):
    def git(*a):
        subprocess.run(["git", "-C", str(tmp_path), "-c", "user.email=t@t", "-c", "user.name=t", *a], check=True, capture_output=True)
    (tmp_path / ".gitignore").write_text("*.so\n")
    (tmp_path / "m.py").write_text("x = 1\n")
    (tmp_path / "fast.pyx").write_text("y = 1\n")
    git("init", "-q")
    git("add", "-A")
    git("commit", "-qm", "old")
    (tmp_path / "fast.so").write_bytes(b"built")
    return tmp_path / "m.py"


def test_built_modules_are_copied(tmp_path):
    (tmp_path / "out").mkdir()
    base_tree(_repo(tmp_path), "HEAD", tmp_path / "out")
    assert (tmp_path / "out" / "fast.so").read_bytes() == b"built"


def test_built_modules_are_left_out_when_their_source_changed(tmp_path):
    target = _repo(tmp_path)
    (tmp_path / "fast.pyx").write_text("y = 2\n")
    (tmp_path / "out").mkdir()
    base_tree(target, "HEAD", tmp_path / "out")
    assert not (tmp_path / "out" / "fast.so").exists()
