import subprocess

from fixwitness.equiv.engine import verify_change

OLD = '''def load(spark, path: str):
    def check(value: str) -> dict:
        return {} if value is None else {"v": value}
    return check(path)
'''
NEW = '''from typing import Optional


def load(spark, path: str):
    """Read one value."""
    def check(value: Optional[str]) -> dict:  # value may be missing
        return {} if value is None else {"v": value}
    return check(path)
'''


def _repo(tmp_path, old, new):
    def git(*a):
        subprocess.run(["git", "-C", str(tmp_path), "-c", "user.email=a@b", "-c", "user.name=a", *a], check=True,
                       capture_output=True)

    git("init", "-q")
    (tmp_path / "m.py").write_text(old)
    git("add", "m.py")
    git("commit", "-qm", "old")
    (tmp_path / "m.py").write_text(new)
    return f"{tmp_path / 'm.py'}:load"


def test_annotation_only_edit_passes_without_running(tmp_path):
    res = verify_change(_repo(tmp_path, OLD, NEW), base="HEAD")
    assert res["verdict"] == "PASS" and res["adapter"] == "source"


def test_changed_code_is_still_run(tmp_path):
    res = verify_change(_repo(tmp_path, OLD, NEW.replace('{"v": value}', '{"w": value}')), base="HEAD")
    assert res.get("adapter") != "source"


def test_no_type_check_is_not_a_change(tmp_path):
    marked = OLD.replace("def load", "@no_type_check\ndef load")
    path = _repo(tmp_path, OLD, "from typing import no_type_check\n\n\n" + marked)
    assert verify_change(path, base="HEAD")["verdict"] == "PASS"
