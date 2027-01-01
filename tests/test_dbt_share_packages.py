"""Installed packages are reused for the base only when they cannot carry the edited code."""
from pathlib import Path

import pytest
pytest.importorskip("sqlglot")

from fixwitness import dbtcheck


def _side(root: Path, packages: str) -> Path:
    root.mkdir()
    (root / "packages.yml").write_text(packages)
    return root


HUB = "packages:\n  - package: org/pkg\n    version: 1.0.0\n"


def _installed(project: Path) -> Path:
    (project / "dbt_packages" / "pkg").mkdir(parents=True)
    (project / "package-lock.yml").write_text("locked\n")
    return project


def test_hub_packages_and_their_lock_are_copied(tmp_path):
    head, base = _installed(_side(tmp_path / "head", HUB)), _side(tmp_path / "base", HUB)
    dbtcheck._share_packages(head, base)
    assert (base / "dbt_packages" / "pkg").is_dir()
    assert (base / "package-lock.yml").read_text() == "locked\n"


@pytest.mark.parametrize("entry", ["  - local: ../\n", "- local: ../\n"])
def test_a_copied_local_package_is_not_shared(tmp_path, entry):
    text = "packages:\n" + entry
    head, base = _installed(_side(tmp_path / "head", text)), _side(tmp_path / "base", text)
    dbtcheck._share_packages(head, base)
    assert not (base / "dbt_packages").exists()


def test_a_linked_package_is_not_shared(tmp_path):
    head, base = _installed(_side(tmp_path / "head", HUB)), _side(tmp_path / "base", HUB)
    (head / "dbt_packages" / "mine").symlink_to(tmp_path, target_is_directory=True)
    dbtcheck._share_packages(head, base)
    assert not (base / "dbt_packages").exists()
